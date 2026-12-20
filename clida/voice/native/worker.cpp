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
//                       (p: how German and English it sounded, when the language was "auto"; p_full
//                       the same with the encoder's full 30 s window, when p was unsure, or --diag)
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
    bool fit = true;  // the encoder's window fitted to the recording (see below)
    bool diag = false;  // also detect the language with the full window, to compare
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
        else if (a == "--no-fit") o.fit = false;
        else if (a == "--diag") o.diag = true;
        else return false;
    }
    return !o.model.empty();
}

// German or English, whichever the audio sounds more like: whisper's own detection among all its
// languages takes a German speaker's English for Dutch now and then. It runs first on a state of its
// own (see main) whose encoder window is short and stays so: the first seconds tell the language,
// fast. Where that is unsure (a German voice after a moment's quiet came out as de 0.15, en 0.22,
// and was translated), the full 30 s window decides (there de 0.99), a second or two more.
constexpr int DETECT_SAMPLES = 16000 * 3;
constexpr float SURE = 0.6f;

struct Odds {
    float de = 0, en = 0;
    bool ok = false;
};

Odds detect_odds(whisper_context * ctx, whisper_state * state, const std::vector<float> & pcm, size_t samples, int threads) {
    Odds odds;
    int n = static_cast<int>(std::min(pcm.size(), samples));
    if (!state || whisper_pcm_to_mel_with_state(ctx, state, pcm.data(), n, threads) != 0) return odds;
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

// A state whose encoder window is the given one for good: whisper.cpp detects with the window of
// the state's call before (it takes audio_ctx only after the detection), so one call on a second
// of silence sets it. That call also loads what the first one loads.
whisper_state * primed_state(whisper_context * ctx, int threads, int window) {
    whisper_state * state = whisper_init_state(ctx);
    if (!state) return nullptr;
    std::vector<float> silence(16000, 0.0f);
    whisper_full_params p = whisper_full_default_params(WHISPER_SAMPLING_GREEDY);
    p.n_threads = threads;
    p.language = "en";
    p.no_timestamps = true;
    p.print_special = p.print_progress = p.print_realtime = p.print_timestamps = false;
    p.audio_ctx = window;
    whisper_full_with_state(ctx, state, p, silence.data(), static_cast<int>(silence.size()));
    return state;
}

// The encoder's window for pcm: the recording and a little room, or 0 (the full 30 s) for a long one.
// The encoder always reads 30 s (1500 positions, 50 a second) otherwise, however short the
// recording; dictation is seconds long, so most of the time would go on silence.
int fitted_window(size_t samples) {
    int fitted = static_cast<int>(samples / 16000.0 * 50.0) + 128;
    return fitted < 1500 ? fitted : 0;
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
    // The states the language is detected on: a short window (see primed_state), and the full one
    // for when that is unsure (a new state has the full window).
    whisper_state * detect = primed_state(ctx, o.threads, fitted_window(DETECT_SAMPLES));
    whisper_state * detect_full = whisper_init_state(ctx);
    answer("{\"ready\":true,\"model\":" + json_string(o.model) + ",\"system\":" +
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
            Odds odds = detect_odds(ctx, detect, pcm, DETECT_SAMPLES, o.threads);
            bool sure = odds.ok && std::max(odds.de, odds.en) >= SURE;
            Odds full;
            if (!sure || o.diag) full = detect_odds(ctx, detect_full, pcm, 16000 * 30, o.threads);
            const Odds & use = !sure && full.ok ? full : odds;
            language = use.ok && use.en > use.de ? "en" : "de";
            odds_text = ",\"p\":" + odds_json(odds);
            if (full.ok) odds_text += ",\"p_full\":" + odds_json(full);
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
        if (o.fit) p.audio_ctx = fitted_window(pcm.size());
        if (!o.vad_model.empty()) {
            p.vad = true;  // only the speech is decoded: silence makes whisper invent subtitles
            p.vad_model_path = o.vad_model.c_str();
        }
        if (whisper_full(ctx, p, pcm.data(), static_cast<int>(pcm.size())) != 0) {
            fail(id, "whisper_full failed");
            continue;
        }
        std::string text;
        for (int i = 0, n = whisper_full_n_segments(ctx); i < n; i++) {
            const char * segment = whisper_full_get_segment_text(ctx, i);
            if (segment) text += segment;
        }
        long ms = static_cast<long>(std::chrono::duration_cast<std::chrono::milliseconds>(
            std::chrono::steady_clock::now() - began).count());
        answer("{\"id\":" + std::to_string(id) + ",\"ok\":true,\"text\":" + json_string(text) +
               ",\"language\":" + json_string(language) + ",\"ms\":" + std::to_string(ms) + odds_text + "}");
    }
    if (detect) whisper_free_state(detect);
    if (detect_full) whisper_free_state(detect_full);
    whisper_free(ctx);
    return 0;
}
