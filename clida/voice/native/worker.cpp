// clida-whisper: the speech recognition worker of CLIDA's voice input (clida/voice/engine.py).
//
// It loads a whisper.cpp model once and keeps it, so a recording is transcribed without loading
// anything. It talks over stdin and stdout only: no port, nothing another program could reach.
//
// At start, one line:   {"ready":true,"model":"...","system":"..."}
//                  or:   {"ready":false,"error":"..."} (and it exits)
// A request:            T <id> <samples> <language> <prompt bytes>\n
//                       then <prompt bytes> of UTF-8 (words whisper should know), then <samples>
//                       samples of PCM, signed 16-bit little-endian, mono, 16 kHz.
//                       language: auto (German or English, whichever is likelier), de or en.
// Its answer, one line: {"id":N,"ok":true,"text":"...","language":"de","ms":123,"p":{"de":0.9,"en":0.1}}
//                       (p: how German and English it sounded, when the language was "auto")
//                  or:   {"id":N,"ok":false,"error":"..."}
// Q\n ends it, and so does the end of stdin. A request it cannot read ends it too (exit 2): the
// stream would be out of step; the engine starts it again.
//
// whisper.cpp's own log goes to stderr.

#include "whisper.h"

#include <algorithm>
#include <cmath>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <iostream>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

namespace {

constexpr long MAX_SAMPLES = 16000L * 130;  // the core stops at 120 s
constexpr long MAX_PROMPT = 4096;
constexpr size_t CHUNK_MAX = 16000 * 28;  // samples whisper gets at once: one window (30 s) and room
constexpr float PIECE_MAX_S = 25.0f;  // seconds of speech before the VAD cuts a piece at a short pause
constexpr size_t GAP = 1600;  // samples of silence between two pieces of speech, as whisper.cpp puts

std::string json_string(const std::string & s) {
    std::string out = "\"";
    for (unsigned char c : s) {
        switch (c) {
            case '"':  out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof buf, "\\u%04x", c);
                    out += buf;
                } else {
                    out += static_cast<char>(c);
                }
        }
    }
    return out + "\"";
}

void answer(const std::string & line) {
    std::fwrite(line.data(), 1, line.size(), stdout);
    std::fputc('\n', stdout);
    std::fflush(stdout);
}

void fail(long id, const std::string & error) {
    answer("{\"id\":" + std::to_string(id) + ",\"ok\":false,\"error\":" + json_string(error) + "}");
}

struct Options {
    std::string model;
    std::string vad_model;
    int threads = 4;
    int beam = 0;  // 0: greedy
    std::string detect_model;  // a small model only for telling the language (see Detector)
    bool fit = true;  // the encoder's window fitted to the recording (see below)
};

bool parse_args(int argc, char ** argv, Options & o) {
    for (int i = 1; i < argc; i++) {
        std::string a = argv[i];
        auto next = [&](void) -> const char * { return i + 1 < argc ? argv[++i] : nullptr; };
        const char * v = nullptr;
        if (a == "--model" && (v = next())) o.model = v;
        else if (a == "--vad-model" && (v = next())) o.vad_model = v;
        else if (a == "--threads" && (v = next())) o.threads = std::max(1, std::atoi(v));
        else if (a == "--beam" && (v = next())) o.beam = std::max(0, std::atoi(v));
        else if (a == "--detect-model" && (v = next())) o.detect_model = v;
        else if (a == "--no-fit") o.fit = false;
        else if (a == "--diag") {}  // was: a second detection to compare; the server may still pass it
        else return false;
    }
    return !o.model.empty();
}

// German or English, whichever the audio sounds more like. whisper's own detection among all its
// languages takes a German speaker's English for Dutch now and then, so only the two are compared.
// It needs the encoder's full 30 s window: with a window cut to a few seconds, a real German voice
// came out as en 0.79 (and was translated), where the full window said de 0.96. The full window is
// slow on a large model, so a small one does it (base: about 0.6 s); without it, the model that
// transcribes.
struct Odds {
    float de = 0, en = 0;
    bool ok = false;
};

Odds detect_odds(whisper_context * ctx, whisper_state * state, const std::vector<float> & pcm, int threads) {
    Odds odds;
    int n = static_cast<int>(std::min<size_t>(pcm.size(), 16000 * 30));
    if (!ctx || !state || whisper_pcm_to_mel_with_state(ctx, state, pcm.data(), n, threads) != 0) return odds;
    std::vector<float> probs(whisper_lang_max_id() + 1, 0.0f);
    if (whisper_lang_auto_detect_with_state(ctx, state, 0, threads, probs.data()) < 0) return odds;
    odds.de = probs[whisper_lang_id("de")];
    odds.en = probs[whisper_lang_id("en")];
    odds.ok = true;
    return odds;
}

std::string odds_json(const Odds & odds) {
    char buf[64];
    std::snprintf(buf, sizeof buf, "{\"de\":%.3f,\"en\":%.3f}", odds.de, odds.en);
    return buf;
}

// The encoder's window for pcm: the recording and a little room, or 0 (the full 30 s) for a long one.
// The encoder always reads 30 s (1500 positions, 50 a second) otherwise, however short the
// recording; dictation is seconds long, so most of the time would go on silence.
int fitted_window(size_t samples) {
    int fitted = static_cast<int>(samples / 16000.0 * 50.0) + 128;
    return fitted < 1500 ? fitted : 0;
}

// The speech in pcm, without the silence, in chunks whisper takes at once. whisper.cpp would do
// the same inside whisper_full (vad = true), but only after the window was fitted: the speech it
// keeps, with a little overlap and silence put between the pieces, can be longer than the
// recording, and what lies past the window is never heard. And with no timestamps it moves on
// 30 s at a time, cutting a word that crosses; here a long recording is cut between pieces.
std::vector<std::vector<float>> speech_chunks(whisper_vad_context * vad, const std::vector<float> & pcm) {
    whisper_vad_params params = whisper_vad_default_params();
    params.max_speech_duration_s = PIECE_MAX_S;
    std::vector<std::vector<float>> chunks;
    whisper_vad_segments * segments =
        whisper_vad_segments_from_samples(vad, params, pcm.data(), static_cast<int>(pcm.size()));
    if (!segments) return chunks;
    const size_t overlap = static_cast<size_t>(params.samples_overlap * 16000.0f);
    std::vector<float> chunk;
    int n = whisper_vad_segments_n_segments(segments);
    for (int i = 0; i < n; i++) {
        // In centiseconds; the end a little later, as whisper.cpp does (not for the last piece).
        size_t from = static_cast<size_t>(whisper_vad_segments_get_segment_t0(segments, i) * 160.0f);
        size_t to = static_cast<size_t>(whisper_vad_segments_get_segment_t1(segments, i) * 160.0f);
        if (i < n - 1) to += overlap;
        to = std::min(to, pcm.size());
        if (from >= to) continue;
        if (!chunk.empty() && chunk.size() + GAP + (to - from) > CHUNK_MAX) {
            chunks.push_back(std::move(chunk));
            chunk.clear();
        }
        if (!chunk.empty()) chunk.insert(chunk.end(), GAP, 0.0f);
        chunk.insert(chunk.end(), pcm.begin() + static_cast<long>(from), pcm.begin() + static_cast<long>(to));
        while (chunk.size() > CHUNK_MAX) {  // a piece the VAD did not cut: cut where it must
            chunks.emplace_back(chunk.begin(), chunk.begin() + static_cast<long>(CHUNK_MAX));
            chunk.erase(chunk.begin(), chunk.begin() + static_cast<long>(CHUNK_MAX));
        }
    }
    if (!chunk.empty()) chunks.push_back(std::move(chunk));
    whisper_vad_free_segments(segments);
    return chunks;
}

}  // namespace

int main(int argc, char ** argv) {
    Options o;
    if (!parse_args(argc, argv, o)) {
        std::fprintf(stderr, "usage: clida-whisper --model FILE [--vad-model FILE] [--threads N] [--beam N]\n");
        return 2;
    }
    whisper_context_params cparams = whisper_context_default_params();
    whisper_context * ctx = whisper_init_from_file_with_params(o.model.c_str(), cparams);
    if (!ctx) {
        answer("{\"ready\":false,\"error\":" + json_string("cannot load " + o.model) + "}");
        return 1;
    }
    // What tells the language: the small model if given (and loadable), else this one. A state of
    // its own: a new state reads the full window (the transcription's state has its window cut).
    whisper_context * lid = o.detect_model.empty() ? nullptr
                          : whisper_init_from_file_with_params(o.detect_model.c_str(), cparams);
    whisper_state * detect = whisper_init_state(lid ? lid : ctx);
    whisper_vad_context * vad = nullptr;
    if (!o.vad_model.empty()) {
        whisper_vad_context_params vparams = whisper_vad_default_context_params();
        vparams.n_threads = o.threads;
        vad = whisper_vad_init_from_file_with_params(o.vad_model.c_str(), vparams);
        if (!vad) {
            answer("{\"ready\":false,\"error\":" + json_string("cannot load " + o.vad_model) + "}");
            return 1;
        }
    }
    answer("{\"ready\":true,\"model\":" + json_string(o.model) + ",\"detect\":" +
           json_string(lid ? o.detect_model : o.model) + ",\"system\":" +
           json_string(whisper_print_system_info()) + "}");

    std::string line;
    while (std::getline(std::cin, line)) {
        if (line == "Q") break;
        std::istringstream head(line);
        std::string op, language;
        long id = -1, samples = -1, prompt_bytes = -1;
        head >> op >> id >> samples >> language >> prompt_bytes;
        if (op != "T" || head.fail() || samples < 0 || samples > MAX_SAMPLES || prompt_bytes < 0 ||
            prompt_bytes > MAX_PROMPT || (language != "auto" && language != "de" && language != "en")) {
            fail(id, "bad request");
            return 2;
        }
        std::string prompt(static_cast<size_t>(prompt_bytes), '\0');
        std::vector<int16_t> raw(static_cast<size_t>(samples));
        if (!std::cin.read(&prompt[0], prompt_bytes) ||
            !std::cin.read(reinterpret_cast<char *>(raw.data()), samples * 2)) {
            fail(id, "request cut short");
            return 2;
        }
        auto began = std::chrono::steady_clock::now();
        std::vector<float> pcm(raw.size());
        for (size_t i = 0; i < raw.size(); i++) {
            // Little-endian on the wire; every platform whisper.cpp builds for is too.
            pcm[i] = static_cast<float>(raw[i]) / 32768.0f;
        }
        if (pcm.size() < 16000) pcm.resize(16000, 0.0f);  // whisper needs a second at least

        std::string odds_text;
        if (language == "auto") {
            Odds odds = detect_odds(lid ? lid : ctx, detect, pcm, o.threads);
            language = odds.ok && odds.en > odds.de ? "en" : "de";
            odds_text = ",\"p\":" + odds_json(odds);
        }

        whisper_full_params p = whisper_full_default_params(o.beam > 0 ? WHISPER_SAMPLING_BEAM_SEARCH
                                                                         : WHISPER_SAMPLING_GREEDY);
        p.n_threads = o.threads;
        if (o.beam > 0) p.beam_search.beam_size = o.beam;
        p.language = language.c_str();
        p.translate = false;
        p.no_context = true;  // nothing from an earlier recording
        p.no_timestamps = true;
        p.single_segment = false;
        p.print_special = p.print_progress = p.print_realtime = p.print_timestamps = false;
        p.suppress_blank = true;
        p.suppress_nst = true;  // no [Musik], (Lachen) and the like
        p.initial_prompt = prompt.empty() ? nullptr : prompt.c_str();
        p.vad = false;  // done here (speech_chunks): only the speech is decoded, silence makes whisper invent subtitles
        // No speech found: nothing to transcribe, an empty text.
        std::vector<std::vector<float>> chunks = vad ? speech_chunks(vad, pcm) : std::vector<std::vector<float>>{pcm};
        std::string text;
        bool failed = false;
        for (auto & chunk : chunks) {
            if (chunk.size() < 16000) chunk.resize(16000, 0.0f);  // whisper needs a second at least
            if (o.fit) p.audio_ctx = fitted_window(chunk.size());
            if (whisper_full(ctx, p, chunk.data(), static_cast<int>(chunk.size())) != 0) {
                failed = true;
                break;
            }
            for (int i = 0, n = whisper_full_n_segments(ctx); i < n; i++) {
                const char * segment = whisper_full_get_segment_text(ctx, i);
                if (segment) text += segment;
            }
        }
        if (failed) {
            fail(id, "whisper_full failed");
            continue;
        }
        long ms = static_cast<long>(std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - began).count());
        answer("{\"id\":" + std::to_string(id) + ",\"ok\":true,\"text\":" + json_string(text) +
               ",\"language\":" + json_string(language) + ",\"ms\":" + std::to_string(ms) + odds_text + "}");
    }
    if (vad) whisper_vad_free(vad);
    if (detect) whisper_free_state(detect);
    if (lid) whisper_free(lid);
    whisper_free(ctx);
    return 0;
}
