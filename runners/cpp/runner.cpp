// AI MiniTask · C++ Runner (C++17, zero third-party deps).
// Equivalent in behavior to runners/python/runner.py.
// Spec: see ../../docs/runner-design.md and ../../docs/grading.md.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <random>
#include <sstream>
#include <string>
#include <thread>
#include <variant>
#include <vector>

#ifdef _WIN32
  #define WIN32_LEAN_AND_MEAN
  #include <windows.h>
#else
  #include <sys/wait.h>
  #include <signal.h>
  #include <unistd.h>
  #include <fcntl.h>
#endif

namespace fs = std::filesystem;
using clock_t_ = std::chrono::steady_clock;

constexpr const char* RUNNER_VERSION = "1.0.0";
constexpr const char* REPORT_SCHEMA_VERSION = "1.0.0";
constexpr const char* FAIL_MESSAGE_CN = "本次考题不通过，请继续加强练习！加油！";

// ===========================================================================
// 1. Minimal JSON model + parser + writer
// ===========================================================================

struct Json;
using JsonObject = std::vector<std::pair<std::string, std::shared_ptr<Json>>>;
using JsonArray  = std::vector<std::shared_ptr<Json>>;

struct Json {
    enum class Type { Null, Bool, Number, String, Array, Object };
    Type type = Type::Null;
    bool b = false;
    double n = 0.0;
    std::string s;
    JsonArray arr;
    JsonObject obj;

    static std::shared_ptr<Json> Null_()   { auto j = std::make_shared<Json>(); j->type = Type::Null;   return j; }
    static std::shared_ptr<Json> Bool_(bool v)        { auto j = std::make_shared<Json>(); j->type = Type::Bool;   j->b = v; return j; }
    static std::shared_ptr<Json> Number_(double v)    { auto j = std::make_shared<Json>(); j->type = Type::Number; j->n = v; return j; }
    static std::shared_ptr<Json> String_(std::string v){ auto j = std::make_shared<Json>(); j->type = Type::String; j->s = std::move(v); return j; }
    static std::shared_ptr<Json> Array_()  { auto j = std::make_shared<Json>(); j->type = Type::Array;  return j; }
    static std::shared_ptr<Json> Object_() { auto j = std::make_shared<Json>(); j->type = Type::Object; return j; }

    const std::shared_ptr<Json>& get(const std::string& key) const {
        static const std::shared_ptr<Json> empty = Null_();
        if (type != Type::Object) return empty;
        for (auto& kv : obj) if (kv.first == key) return kv.second;
        return empty;
    }
    bool is_null()   const { return type == Type::Null; }
    bool is_bool()   const { return type == Type::Bool; }
    bool is_number() const { return type == Type::Number; }
    bool is_string() const { return type == Type::String; }
    bool is_array()  const { return type == Type::Array; }
    bool is_object() const { return type == Type::Object; }
};

// ----- Parser -----

struct JsonError : std::runtime_error {
    using std::runtime_error::runtime_error;
};

class JsonParser {
public:
    explicit JsonParser(const std::string& s) : s_(s), i_(0) {}
    std::shared_ptr<Json> parse() {
        skip_ws();
        auto v = parse_value();
        skip_ws();
        if (i_ < s_.size()) throw JsonError("trailing data at byte " + std::to_string(i_));
        return v;
    }
private:
    const std::string& s_;
    size_t i_;
    char peek() const { return i_ < s_.size() ? s_[i_] : '\0'; }
    void skip_ws() {
        while (i_ < s_.size()) {
            char c = s_[i_];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') i_++;
            else break;
        }
    }
    std::shared_ptr<Json> parse_value() {
        skip_ws();
        char c = peek();
        if (c == '{') return parse_object();
        if (c == '[') return parse_array();
        if (c == '"') return Json::String_(parse_string());
        if (c == 't' || c == 'f') return parse_bool();
        if (c == 'n') return parse_null();
        if (c == '-' || (c >= '0' && c <= '9')) return parse_number();
        throw JsonError("unexpected char at " + std::to_string(i_));
    }
    std::shared_ptr<Json> parse_object() {
        i_++;
        auto j = Json::Object_();
        skip_ws();
        if (peek() == '}') { i_++; return j; }
        while (true) {
            skip_ws();
            std::string k = parse_string();
            skip_ws();
            if (peek() != ':') throw JsonError("expected ':' at " + std::to_string(i_));
            i_++;
            auto v = parse_value();
            j->obj.emplace_back(std::move(k), std::move(v));
            skip_ws();
            char c = peek();
            if (c == ',') { i_++; continue; }
            if (c == '}') { i_++; return j; }
            throw JsonError("expected ',' or '}' at " + std::to_string(i_));
        }
    }
    std::shared_ptr<Json> parse_array() {
        i_++;
        auto j = Json::Array_();
        skip_ws();
        if (peek() == ']') { i_++; return j; }
        while (true) {
            auto v = parse_value();
            j->arr.push_back(std::move(v));
            skip_ws();
            char c = peek();
            if (c == ',') { i_++; continue; }
            if (c == ']') { i_++; return j; }
            throw JsonError("expected ',' or ']' at " + std::to_string(i_));
        }
    }
    std::string parse_string() {
        if (peek() != '"') throw JsonError("expected '\"' at " + std::to_string(i_));
        i_++;
        std::string out;
        while (i_ < s_.size()) {
            char c = s_[i_++];
            if (c == '"') return out;
            if (c == '\\') {
                if (i_ >= s_.size()) throw JsonError("escape at EOF");
                char esc = s_[i_++];
                switch (esc) {
                    case '"':  out.push_back('"'); break;
                    case '\\': out.push_back('\\'); break;
                    case '/':  out.push_back('/'); break;
                    case 'n':  out.push_back('\n'); break;
                    case 'r':  out.push_back('\r'); break;
                    case 't':  out.push_back('\t'); break;
                    case 'b':  out.push_back('\b'); break;
                    case 'f':  out.push_back('\f'); break;
                    case 'u': {
                        if (i_ + 4 > s_.size()) throw JsonError("short u-escape");
                        unsigned int code = 0;
                        for (int k = 0; k < 4; k++) {
                            char h = s_[i_++];
                            unsigned int d;
                            if (h >= '0' && h <= '9') d = h - '0';
                            else if (h >= 'a' && h <= 'f') d = h - 'a' + 10;
                            else if (h >= 'A' && h <= 'F') d = h - 'A' + 10;
                            else throw JsonError("bad hex in u-escape");
                            code = (code << 4) | d;
                        }
                        // BMP only; encode as UTF-8
                        if (code < 0x80) {
                            out.push_back(static_cast<char>(code));
                        } else if (code < 0x800) {
                            out.push_back(static_cast<char>(0xC0 | (code >> 6)));
                            out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
                        } else {
                            out.push_back(static_cast<char>(0xE0 | (code >> 12)));
                            out.push_back(static_cast<char>(0x80 | ((code >> 6) & 0x3F)));
                            out.push_back(static_cast<char>(0x80 | (code & 0x3F)));
                        }
                        break;
                    }
                    default: throw JsonError("bad escape");
                }
            } else {
                out.push_back(c);
            }
        }
        throw JsonError("unterminated string");
    }
    std::shared_ptr<Json> parse_bool() {
        if (s_.compare(i_, 4, "true") == 0)  { i_ += 4; return Json::Bool_(true); }
        if (s_.compare(i_, 5, "false") == 0) { i_ += 5; return Json::Bool_(false); }
        throw JsonError("bad bool");
    }
    std::shared_ptr<Json> parse_null() {
        if (s_.compare(i_, 4, "null") == 0) { i_ += 4; return Json::Null_(); }
        throw JsonError("bad null");
    }
    std::shared_ptr<Json> parse_number() {
        size_t start = i_;
        if (peek() == '-') i_++;
        while (i_ < s_.size()) {
            char c = s_[i_];
            if ((c >= '0' && c <= '9') || c == '.' || c == 'e' || c == 'E'
                || c == '+' || c == '-') i_++;
            else break;
        }
        try {
            return Json::Number_(std::stod(s_.substr(start, i_ - start)));
        } catch (std::exception& e) {
            throw JsonError(std::string("bad number: ") + e.what());
        }
    }
};

std::shared_ptr<Json> parse_json(const std::string& s) {
    // Strip optional UTF-8 BOM. Windows IDEs often save files with a BOM by
    // default; rejecting them would needlessly break candidate's manifest.json.
    if (s.size() >= 3 &&
        static_cast<uint8_t>(s[0]) == 0xEF &&
        static_cast<uint8_t>(s[1]) == 0xBB &&
        static_cast<uint8_t>(s[2]) == 0xBF) {
        return JsonParser(s.substr(3)).parse();
    }
    return JsonParser(s).parse();
}

// ----- Writer -----

static void pad(int indent, std::ostringstream& out) {
    for (int i = 0; i < indent * 2; i++) out.put(' ');
}
static void write_string(const std::string& s, std::ostringstream& out) {
    out.put('"');
    for (char c : s) {
        switch (c) {
            case '"':  out << "\\\""; break;
            case '\\': out << "\\\\"; break;
            case '\n': out << "\\n"; break;
            case '\r': out << "\\r"; break;
            case '\t': out << "\\t"; break;
            case '\b': out << "\\b"; break;
            case '\f': out << "\\f"; break;
            default:
                if (static_cast<unsigned char>(c) < 0x20) {
                    char buf[8]; std::snprintf(buf, sizeof(buf), "\\u%04x", static_cast<unsigned>(c));
                    out << buf;
                } else {
                    out.put(c);
                }
        }
    }
    out.put('"');
}
static void write_json(const std::shared_ptr<Json>& j, int indent, std::ostringstream& out) {
    if (!j || j->is_null()) { out << "null"; return; }
    if (j->is_bool()) { out << (j->b ? "true" : "false"); return; }
    if (j->is_number()) {
        double n = j->n;
        if (std::isfinite(n) && n == std::floor(n) && std::abs(n) < 1e17) {
            out << static_cast<long long>(n);
        } else {
            out << n;
        }
        return;
    }
    if (j->is_string()) { write_string(j->s, out); return; }
    if (j->is_array()) {
        if (j->arr.empty()) { out << "[]"; return; }
        out << '[';
        for (size_t k = 0; k < j->arr.size(); k++) {
            if (k > 0) out << ',';
            out << '\n';
            pad(indent + 1, out);
            write_json(j->arr[k], indent + 1, out);
        }
        out << '\n';
        pad(indent, out);
        out << ']';
        return;
    }
    if (j->is_object()) {
        if (j->obj.empty()) { out << "{}"; return; }
        out << '{';
        for (size_t k = 0; k < j->obj.size(); k++) {
            if (k > 0) out << ',';
            out << '\n';
            pad(indent + 1, out);
            write_string(j->obj[k].first, out);
            out << ": ";
            write_json(j->obj[k].second, indent + 1, out);
        }
        out << '\n';
        pad(indent, out);
        out << '}';
        return;
    }
}

std::string json_pretty(const std::shared_ptr<Json>& j) {
    std::ostringstream out;
    write_json(j, 0, out);
    out << '\n';
    return out.str();
}

// Helpers for building JSON quickly
static std::shared_ptr<Json> jstr(const std::string& s) { return Json::String_(s); }
static std::shared_ptr<Json> jnum(double n)              { return Json::Number_(n); }
static std::shared_ptr<Json> jbool(bool b)               { return Json::Bool_(b); }
static std::shared_ptr<Json> jnull()                     { return Json::Null_(); }
static std::shared_ptr<Json> jobj(std::initializer_list<std::pair<std::string, std::shared_ptr<Json>>> init) {
    auto j = Json::Object_();
    for (auto& kv : init) j->obj.emplace_back(kv.first, kv.second);
    return j;
}
[[maybe_unused]] static std::shared_ptr<Json> jarr(std::initializer_list<std::shared_ptr<Json>> init) {
    auto j = Json::Array_();
    for (auto& v : init) j->arr.push_back(v);
    return j;
}

// ===========================================================================
// 2. PNG header
// ===========================================================================

static const uint8_t PNG_MAGIC[8] = {0x89, 'P', 'N', 'G', 0x0d, 0x0a, 0x1a, 0x0a};

struct PngError : std::runtime_error { using std::runtime_error::runtime_error; };

static std::pair<uint32_t, uint32_t> read_png_dimensions(const fs::path& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw PngError("open: cannot open " + path.string());
    uint8_t buf[24];
    f.read(reinterpret_cast<char*>(buf), 24);
    if (f.gcount() < 24) throw PngError("short read");
    for (int i = 0; i < 8; i++) {
        if (buf[i] != PNG_MAGIC[i]) throw PngError("bad PNG magic");
    }
    if (buf[12] != 'I' || buf[13] != 'H' || buf[14] != 'D' || buf[15] != 'R') {
        throw PngError("not IHDR chunk");
    }
    uint32_t w = (uint32_t(buf[16]) << 24) | (uint32_t(buf[17]) << 16)
               | (uint32_t(buf[18]) << 8)  |  uint32_t(buf[19]);
    uint32_t h = (uint32_t(buf[20]) << 24) | (uint32_t(buf[21]) << 16)
               | (uint32_t(buf[22]) << 8)  |  uint32_t(buf[23]);
    return {w, h};
}

// ===========================================================================
// 3. Validator engine (per-task validation driven by validator.json)
// ===========================================================================

struct ValidatorEngine {
    std::shared_ptr<Json> config; // null = fallback to hardcoded PNG/DXF

    static ValidatorEngine load_for_task(const std::string& task_id, const fs::path& repo_root) {
        ValidatorEngine e;
        fs::path p = repo_root / "tasks" / task_id / "validator.json";
        if (!fs::exists(p)) {
            throw std::runtime_error("validator.json missing for task '" + task_id +
                                      "' at " + p.string());
        }
        std::ifstream f(p);
        std::ostringstream ss; ss << f.rdbuf();
        e.config = parse_json(ss.str());
        if (!e.config || !e.config->is_object()) {
            throw std::runtime_error("validator.json must be a JSON object");
        }
        const char* required[] = {"inputs", "outputFiles", "outputCount", "outputManifest"};
        std::vector<std::string> missing;
        for (auto* k : required) {
            bool found = false;
            for (auto& kv : e.config->obj) if (kv.first == k) { found = true; break; }
            if (!found) missing.emplace_back(k);
        }
        if (!missing.empty()) {
            std::string msg = "validator.json missing required top-level keys: [";
            for (size_t i = 0; i < missing.size(); i++) {
                if (i) msg += ", ";
                msg += "'" + missing[i] + "'";
            }
            msg += "]";
            throw std::runtime_error(msg);
        }
        return e;
    }

    // ----- Input args -----

    std::vector<std::string> build_input_args(const fs::path& case_dir) const {
        std::vector<std::string> out;
        auto& inputs = config->get("inputs");
        auto& files = inputs->get("files");
        if (files->is_array()) {
            for (auto& f : files->arr) {
                std::string flag = f->get("flag")->is_string() ? f->get("flag")->s : "";
                std::string name = f->get("name")->is_string() ? f->get("name")->s : "";
                if (flag.empty() || name.empty()) continue;
                out.push_back(flag);
                out.push_back(fs::absolute(case_dir / name).string());
            }
        }
        return out;
    }

    // Declared input fixture file names (per validator.json inputs.files).
    std::vector<std::string> input_file_names() const {
        std::vector<std::string> names;
        auto& inputs = config->get("inputs");
        auto& files = inputs->get("files");
        if (files->is_array()) {
            for (auto& f : files->arr) {
                std::string name = f->get("name")->is_string() ? f->get("name")->s : "";
                names.push_back(name);
            }
        }
        return names;
    }

    std::vector<std::string> input_file_paths(const fs::path& case_dir) const {
        std::vector<std::string> paths;
        for (auto& n : input_file_names()) {
            paths.push_back((case_dir / n).string());
        }
        return paths;
    }

    std::string output_dir_flag() const {
        auto& inputs = config->get("inputs");
        auto& v = inputs->get("outputDirFlag");
        return v->is_string() && !v->s.empty() ? v->s : "--output-dir";
    }

    // ----- Count -----

    // returns (count, error_message). error_message empty on success.
    std::pair<int64_t, std::string> derive_expected_count(
        const std::shared_ptr<Json>& expected, const fs::path& case_dir) const {

        auto& cc = config->get("outputCount");
        std::string fromExpected = cc->get("fromExpected")->is_string()
            ? cc->get("fromExpected")->s : "";
        if (!fromExpected.empty()) {
            auto& v = expected->get(fromExpected);
            if (v->is_number()) return {(int64_t)v->n, ""};
        }
        auto& fb = cc->get("fallbackFromInputFile");
        if (!fb->is_object()) {
            return {0, "expected." + fromExpected + " is null and no fallback configured"};
        }
        std::string fbFile = fb->get("file")->is_string() ? fb->get("file")->s : "";
        auto& pathArr = fb->get("countPath");
        std::string endpointType = fb->get("endpointType")->is_string()
            ? fb->get("endpointType")->s : "any";

        std::ifstream df(case_dir / fbFile);
        if (!df) return {0, "could not open " + fbFile};
        std::ostringstream dss; dss << df.rdbuf();
        std::shared_ptr<Json> data;
        try {
            data = parse_json(dss.str());
        } catch (const std::exception& e) {
            return {0, std::string("could not parse ") + fbFile + ": " + e.what()};
        }

        std::vector<std::string> path;
        if (pathArr->is_array()) {
            for (size_t i = 0; i < pathArr->arr.size(); i++) {
                auto& p = pathArr->arr[i];
                if (!p->is_string()) {
                    return {0,
                        "validator.json fallbackFromInputFile.countPath["
                        + std::to_string(i) + "] must be a string, got "
                        + json_type_name(p)};
                }
                path.push_back(p->s);
            }
        }
        return {count_by_json_path(data, path, endpointType), ""};
    }

    static std::string json_type_name(const std::shared_ptr<Json>& v) {
        if (!v) return "?";
        if (v->is_null())   return "null";
        if (v->is_bool())   return "boolean";
        if (v->is_number()) return "number";
        if (v->is_string()) return "string";
        if (v->is_array())  return "array";
        if (v->is_object()) return "object";
        return "?";
    }

    static int64_t count_by_json_path(const std::shared_ptr<Json>& node,
                                       const std::vector<std::string>& path,
                                       const std::string& endpoint_type) {
        std::vector<std::shared_ptr<Json>> nodes;
        nodes.push_back(node);
        for (auto& step : path) {
            std::vector<std::shared_ptr<Json>> next;
            if (step == "*") {
                for (auto& n : nodes) {
                    if (n->is_array()) {
                        for (auto& item : n->arr) next.push_back(item);
                    }
                }
            } else {
                for (auto& n : nodes) {
                    if (n->is_object()) {
                        for (auto& kv : n->obj) {
                            if (kv.first == step) {
                                next.push_back(kv.second);
                                break;
                            }
                        }
                    }
                }
            }
            nodes = next;
        }
        int64_t c = 0;
        for (auto& n : nodes) {
            if (endpoint_type == "object" && n->is_object()) c++;
            else if (endpoint_type == "array" && n->is_array()) c++;
            else if (endpoint_type != "object" && endpoint_type != "array") c++;
        }
        return c;
    }

    // ----- Output files -----

    std::string output_extension() const {
        auto& of = config->get("outputFiles");
        auto& v = of->get("extension");
        return v->is_string() ? v->s : ".png";
    }

    std::pair<uint32_t, uint32_t> expected_dimensions() const {
        auto& of = config->get("outputFiles");
        auto& dim = of->get("fixedDimensions");
        if (dim->is_array() && dim->arr.size() >= 2 &&
            dim->arr[0]->is_number() && dim->arr[1]->is_number()) {
            return {(uint32_t)dim->arr[0]->n, (uint32_t)dim->arr[1]->n};
        }
        return {0, 0}; // skip dim check
    }

    std::vector<fs::path> list_output_files(const fs::path& ts_dir) const {
        std::string ext = output_extension();
        std::transform(ext.begin(), ext.end(), ext.begin(),
                       [](unsigned char c){ return std::tolower(c); });
        std::vector<fs::path> out;
        for (auto& e : fs::directory_iterator(ts_dir)) {
            if (!e.is_regular_file()) continue;
            std::string pe = e.path().extension().string();
            std::transform(pe.begin(), pe.end(), pe.begin(),
                           [](unsigned char c){ return std::tolower(c); });
            if (pe == ext) out.push_back(e.path());
        }
        std::sort(out.begin(), out.end());
        return out;
    }

    struct FileCheck { uint32_t w; uint32_t h; std::string err; };

    FileCheck check_output_file(const fs::path& p) const {
        auto& of = config->get("outputFiles");

        auto& magic = of->get("magicHex");
        if (magic->is_string() && !magic->s.empty()) {
            int offset = of->get("magicOffset")->is_number() ? (int)of->get("magicOffset")->n : 0;
            std::vector<uint8_t> exp_bytes;
            const std::string& hex = magic->s;
            if (hex.size() & 1) return {0, 0, "validator magicHex odd length"};
            for (size_t i = 0; i < hex.size(); i += 2) {
                auto h = [](char c) -> int {
                    if (c >= '0' && c <= '9') return c - '0';
                    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
                    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
                    return -1;
                };
                int hi = h(hex[i]); int lo = h(hex[i+1]);
                if (hi < 0 || lo < 0) return {0, 0, "validator magicHex non-hex char"};
                exp_bytes.push_back((uint8_t)((hi << 4) | lo));
            }
            std::ifstream f(p, std::ios::binary);
            if (!f) return {0, 0, "cannot open file"};
            f.seekg(offset);
            std::vector<uint8_t> got(exp_bytes.size());
            f.read(reinterpret_cast<char*>(got.data()), exp_bytes.size());
            if ((size_t)f.gcount() < exp_bytes.size()) return {0, 0, "short read for magic"};
            for (size_t i = 0; i < exp_bytes.size(); i++) {
                if (got[i] != exp_bytes[i]) return {0, 0, "bad magic bytes"};
            }
        }

        std::string parser = of->get("dimensionParser")->is_string()
            ? of->get("dimensionParser")->s : "fixed";
        if (parser == "fixed") return {0, 0, ""};
        if (parser == "png-ihdr") {
            try {
                auto [w, h] = read_png_dimensions(p);
                return {w, h, ""};
            } catch (const std::exception& e) {
                return {0, 0, e.what()};
            }
        }
        return {0, 0, "unknown dimensionParser: " + parser};
    }

    // ----- Manifest -----

    std::string manifest_filename() const {
        auto& v = config->get("outputManifest")->get("filename");
        return v->is_string() && !v->s.empty() ? v->s : "output.json";
    }

    std::vector<std::string> validate_manifest_schema(const std::shared_ptr<Json>& manifest) const {
        std::vector<std::string> violations;
        auto& om = config->get("outputManifest");
        auto& fields = om->get("requiredFields");
        if (!fields->is_array()) return violations;
        for (auto& f : fields->arr) {
            std::string path = f->get("path")->is_string() ? f->get("path")->s : "";
            std::string type = f->get("type")->is_string() ? f->get("type")->s : "";
            bool opt = f->get("optional")->is_bool() && f->get("optional")->b;
            check_path(manifest, path, type, opt, violations);
        }
        return violations;
    }

    static std::vector<std::string> parse_path_segments(const std::string& p) {
        std::vector<std::string> out;
        size_t i = 0;
        while (i < p.size()) {
            size_t j = i;
            while (j < p.size() && p[j] != '.' && p[j] != '[') j++;
            if (j > i) out.push_back(p.substr(i, j - i));
            if (j < p.size() && p[j] == '[') {
                size_t k = p.find(']', j);
                if (k == std::string::npos) break;
                out.push_back("*");
                i = k + 1;
                if (i < p.size() && p[i] == '.') i++;
            } else if (j < p.size() && p[j] == '.') {
                i = j + 1;
            } else {
                i = j;
            }
        }
        return out;
    }

    static void check_path(const std::shared_ptr<Json>& root, const std::string& path,
                            const std::string& type_expr, bool optional,
                            std::vector<std::string>& violations) {
        auto segs = parse_path_segments(path);
        visit_path(root, segs, 0, type_expr, optional, "$", violations);
    }

    static void visit_path(const std::shared_ptr<Json>& node, const std::vector<std::string>& segs,
                           size_t idx, const std::string& type_expr, bool optional,
                           const std::string& crumb, std::vector<std::string>& violations) {
        if (idx == segs.size()) {
            if (node->is_null() && type_option_includes(type_expr, "null")) return;
            if (!matches_type(node, type_expr)) {
                if (!(optional && node->is_null())) {
                    violations.push_back(crumb + ": expected " + type_expr + ", got " + json_type_of(node));
                }
            }
            return;
        }
        const std::string& seg = segs[idx];
        if (seg == "*") {
            if (!node->is_array()) {
                if (!optional) {
                    violations.push_back(crumb + ": expected array, got " + json_type_of(node));
                }
                return;
            }
            for (size_t i = 0; i < node->arr.size(); i++) {
                visit_path(node->arr[i], segs, idx + 1, type_expr, optional,
                           crumb + "[" + std::to_string(i) + "]", violations);
            }
            return;
        }
        if (!node->is_object()) {
            violations.push_back(crumb + ": expected object, got " + json_type_of(node));
            return;
        }
        std::shared_ptr<Json> next;
        for (auto& kv : node->obj) {
            if (kv.first == seg) { next = kv.second; break; }
        }
        if (!next) {
            if (!optional) violations.push_back(crumb + "." + seg + ": missing");
            return;
        }
        visit_path(next, segs, idx + 1, type_expr, optional, crumb + "." + seg, violations);
    }

    static bool type_option_includes(const std::string& t, const std::string& target) {
        size_t i = 0;
        while (i < t.size()) {
            size_t j = t.find('|', i);
            if (j == std::string::npos) j = t.size();
            std::string opt = t.substr(i, j - i);
            // trim
            size_t s = opt.find_first_not_of(" \t");
            size_t e = opt.find_last_not_of(" \t");
            if (s != std::string::npos) opt = opt.substr(s, e - s + 1);
            else opt = "";
            if (opt == target) return true;
            i = (j == t.size()) ? j : j + 1;
        }
        return false;
    }

    static bool matches_type(const std::shared_ptr<Json>& v, const std::string& t) {
        size_t i = 0;
        while (i < t.size()) {
            size_t j = t.find('|', i);
            if (j == std::string::npos) j = t.size();
            std::string opt = t.substr(i, j - i);
            size_t s = opt.find_first_not_of(" \t");
            size_t e = opt.find_last_not_of(" \t");
            if (s != std::string::npos) opt = opt.substr(s, e - s + 1);
            else opt = "";
            if (opt == "object"  && v->is_object())  return true;
            if (opt == "array"   && v->is_array())   return true;
            if (opt == "string"  && v->is_string())  return true;
            if (opt == "boolean" && v->is_bool())    return true;
            if (opt == "null"    && v->is_null())    return true;
            if (opt == "integer" && v->is_number() && v->n == std::floor(v->n)) return true;
            if (opt == "number"  && v->is_number())  return true;
            i = (j == t.size()) ? j : j + 1;
        }
        return false;
    }

    static std::string json_type_of(const std::shared_ptr<Json>& v) {
        if (!v || v->is_null()) return "null";
        if (v->is_bool())    return "boolean";
        if (v->is_number())  return "number";
        if (v->is_string())  return "string";
        if (v->is_array())   return "array";
        if (v->is_object())  return "object";
        return "?";
    }

    // ----- Counters -----

    struct CountersResult { bool ok; std::string msg; int64_t succeeded; int64_t failed; };

    // Stable cross-runner format for JSON values in error messages.
    // Whole-number floats render as integer (so 8.0 -> "8"); matches the
    // same rule applied in Python/Go/Java/Rust runners.
    static std::string fmt_json_value(const std::shared_ptr<Json>& v) {
        if (!v || v->is_null()) return "null";
        if (v->is_bool())   return v->b ? "true" : "false";
        if (v->is_number()) {
            double n = v->n;
            if (std::isfinite(n) && n == std::floor(n) && std::abs(n) < 1e17) {
                return std::to_string((int64_t)n);
            }
            std::ostringstream oss;
            oss << n;
            return oss.str();
        }
        if (v->is_string()) return v->s;
        if (v->is_array())  return "[array]";
        if (v->is_object()) return "[object]";
        return "?";
    }

    CountersResult validate_counters(const std::shared_ptr<Json>& manifest, int64_t expected_count) const {
        auto& md = manifest->get("metadata");
        int64_t succeeded = md->get("succeeded")->is_number() ? (int64_t)md->get("succeeded")->n : -1;
        int64_t failed    = md->get("failed")->is_number()    ? (int64_t)md->get("failed")->n    : -1;

        auto& om = config->get("outputManifest");
        auto& rules = om->get("countersMatch");
        if (!rules->is_array()) return {true, "", succeeded, failed};
        for (auto& r : rules->arr) {
            std::string path = r->get("path")->is_string() ? r->get("path")->s : "";
            auto& expected_v = r->get("equals");
            std::shared_ptr<Json> actual = navigate_path(manifest, path);
            // Resolve template
            if (expected_v->is_string() && expected_v->s == "{expectedCount}") {
                if (!actual->is_number() || (int64_t)actual->n != expected_count) {
                    return {false,
                        "output.json " + path + "=" + fmt_json_value(actual) +
                        ", expected " + std::to_string(expected_count),
                        succeeded, failed};
                }
            } else if (expected_v->is_number()) {
                if (!actual->is_number() || actual->n != expected_v->n) {
                    return {false,
                        "output.json " + path + "=" + fmt_json_value(actual) +
                        ", expected " + fmt_json_value(expected_v),
                        succeeded, failed};
                }
            } else if (expected_v->is_string()) {
                if (!actual->is_string() || actual->s != expected_v->s) {
                    return {false,
                        "output.json " + path + "=" + fmt_json_value(actual) +
                        ", expected " + fmt_json_value(expected_v),
                        succeeded, failed};
                }
            }
        }
        return {true, "", succeeded, failed};
    }

    static std::shared_ptr<Json> navigate_path(const std::shared_ptr<Json>& root, const std::string& path) {
        std::shared_ptr<Json> node = root;
        size_t i = 0;
        while (i < path.size()) {
            size_t j = path.find('.', i);
            if (j == std::string::npos) j = path.size();
            std::string seg = path.substr(i, j - i);
            if (!node->is_object()) return Json::Null_();
            std::shared_ptr<Json> next;
            for (auto& kv : node->obj) {
                if (kv.first == seg) { next = kv.second; break; }
            }
            if (!next) return Json::Null_();
            node = next;
            i = (j == path.size()) ? j : j + 1;
        }
        return node;
    }

    // ----- Error codes -----

    std::string error_code(const std::string& kind) const {
        static const std::map<std::string, std::string> defaults = {
            {"format",     "PNG_FILE_UNREADABLE"},
            {"dimensions", "PNG_DIMENSION_MISMATCH"},
            {"count",      "PNG_COUNT_MISMATCH"},
            {"missing",    "OUTPUT_JSON_MISSING"},
            {"parseError", "OUTPUT_JSON_PARSE_ERROR"},
            {"schema",     "OUTPUT_JSON_SCHEMA_VIOLATION"},
            {"counters",   "MANIFEST_COUNTERS_MISMATCH"},
        };
        auto it = defaults.find(kind);
        std::string fallback = it != defaults.end() ? it->second : "RUNNER_INTERNAL_ERROR";

        auto pick = [&fallback](const std::shared_ptr<Json>& node, const std::string& key) {
            auto& v = node->get(key);
            return v->is_string() && !v->s.empty() ? v->s : fallback;
        };
        auto& of = config->get("outputFiles");
        auto& oc = config->get("outputCount");
        auto& om = config->get("outputManifest");
        if (kind == "format")     return pick(of, "errorOnFormat");
        if (kind == "dimensions") return pick(of, "errorOnDimensions");
        if (kind == "count")      return pick(oc, "errorOnMismatch");
        if (kind == "missing")    return pick(om, "errorOnMissing");
        if (kind == "parseError") return pick(om, "errorOnParseError");
        if (kind == "schema")     return pick(om, "errorOnSchemaViolation");
        if (kind == "counters")   return pick(om, "errorOnCounters");
        return fallback;
    }
};

// ===========================================================================
// 5. Grading
// ===========================================================================

static const char* GRADE_ORDER[] = {"S", "A", "B", "C", "D", "FAIL"};
static const size_t GRADE_COUNT = 6;

static int grade_rank(const std::string& g) {
    for (size_t i = 0; i < GRADE_COUNT; i++) if (g == GRADE_ORDER[i]) return (int)i;
    return 99;
}
static const char* rank_grade(int r) { return (r >= 0 && r < (int)GRADE_COUNT) ? GRADE_ORDER[r] : "FAIL"; }
static std::shared_ptr<Json> base_score(const std::string& g) {
    if (g == "S") return jnum(100);
    if (g == "A") return jnum(90);
    if (g == "B") return jnum(80);
    if (g == "C") return jnum(70);
    if (g == "D") return jnum(60);
    return jnull();
}
static std::string grade_from_elapsed(double s, const std::map<std::string, double>& thresholds) {
    for (auto letter : {"S", "A", "B", "C", "D"}) {
        auto it = thresholds.find(letter);
        if (it != thresholds.end() && s < it->second) return letter;
    }
    return "FAIL";
}

// ===========================================================================
// 6. Language dispatch
// ===========================================================================

static bool is_windows() {
#ifdef _WIN32
    return true;
#else
    return false;
#endif
}

static std::vector<std::string> build_cmd(const std::string& language,
                                          const fs::path& solution_dir,
                                          const std::string& entrypoint) {
    std::string ep_abs = (solution_dir / entrypoint).string();
    std::string lang = language;
    std::transform(lang.begin(), lang.end(), lang.begin(),
                   [](unsigned char c){ return std::tolower(c); });
    if (lang == "python" || lang == "python3") return {"python3", ep_abs};
    if (lang == "node") return {"node", ep_abs};
    if (lang == "java-jar") return {"java", "-jar", ep_abs};
    if (lang == "java") {
        std::string cp = (solution_dir / "build").string();
        return {"java", "-cp", cp, entrypoint};
    }
    if (lang == "go" || lang == "cpp" || lang == "binary" || lang == "rust") return {ep_abs};
    if (lang == "shell") {
        return is_windows() ? std::vector<std::string>{"cmd", "/c", ep_abs}
                            : std::vector<std::string>{"bash", ep_abs};
    }
    throw std::runtime_error("unknown manifest.language: " + language);
}

// ===========================================================================
// 7. Subprocess
// ===========================================================================

struct SubResult {
    std::vector<std::string> cmd;
    std::string cwd;
    int exit_code = -1;
    bool timed_out = false;
    std::string stdout_tail;
    std::string stderr_tail;
    double elapsed_seconds = 0.0;
    bool spawn_failed = false;
    std::string spawn_error;
};

static std::string tail_bytes(const std::string& b, size_t n) {
    if (b.size() <= n) return b;
    // Start at the trailing N bytes, then advance to the next valid UTF-8
    // sequence boundary so the result is well-formed (matches Python/Rust
    // semantics — partial multi-byte chars at the head get dropped, not
    // emitted as mojibake).
    size_t start = b.size() - n;
    while (start < b.size() &&
           (static_cast<uint8_t>(b[start]) & 0xC0) == 0x80) {
        ++start;
    }
    return b.substr(start);
}

#ifndef _WIN32
static SubResult run_subprocess_posix(const std::vector<std::string>& cmd, const fs::path& cwd,
                                      const std::map<std::string, std::string>& env_extra,
                                      double timeout_sec) {
    SubResult r;
    r.cmd = cmd;
    r.cwd = cwd.string();

    int out_pipe[2] = {-1, -1}, err_pipe[2] = {-1, -1};
    int spawn_errpipe[2] = {-1, -1};
    if (pipe(out_pipe) < 0) {
        r.exit_code = -1;
        r.spawn_failed = true; r.spawn_error = "pipe() failed for stdout";
        r.stderr_tail = r.spawn_error;
        return r;
    }
    if (pipe(err_pipe) < 0) {
        close(out_pipe[0]); close(out_pipe[1]);
        r.exit_code = -1;
        r.spawn_failed = true; r.spawn_error = "pipe() failed for stderr";
        r.stderr_tail = r.spawn_error;
        return r;
    }
    // Self-pipe trick: if exec*v fails, the child writes errno here.
    // On successful exec, FD_CLOEXEC closes the write end and parent sees EOF.
    if (pipe(spawn_errpipe) < 0) {
        close(out_pipe[0]); close(out_pipe[1]);
        close(err_pipe[0]); close(err_pipe[1]);
        r.exit_code = -1;
        r.spawn_failed = true; r.spawn_error = "pipe() failed for spawn errpipe";
        r.stderr_tail = r.spawn_error;
        return r;
    }
    fcntl(spawn_errpipe[1], F_SETFD, fcntl(spawn_errpipe[1], F_GETFD) | FD_CLOEXEC);

    auto t0 = clock_t_::now();
    pid_t pid = fork();
    if (pid < 0) {
        close(out_pipe[0]); close(out_pipe[1]);
        close(err_pipe[0]); close(err_pipe[1]);
        close(spawn_errpipe[0]); close(spawn_errpipe[1]);
        r.exit_code = -1;
        r.spawn_failed = true; r.spawn_error = "fork() failed";
        r.stderr_tail = r.spawn_error;
        return r;
    }
    // Parent: race-close. Both parent and child call setpgid(pid, pid).
    // Whichever wins, the child ends up in its own process group; if the
    // parent loses (child already setpgid'd), the call is a harmless no-op.
    // EACCES on already-execed child is also harmless (ignored).
    if (pid > 0) { setpgid(pid, pid); }
    if (pid == 0) {
        // Child: helper to send errno upstream then exit.
        auto bail = [&](int e) {
            (void)write(spawn_errpipe[1], &e, sizeof(e));
            _exit(127);
        };
        // Become leader of its own process group BEFORE execvp.
        if (setpgid(0, 0) < 0) { bail(errno); }
        dup2(out_pipe[1], STDOUT_FILENO);
        dup2(err_pipe[1], STDERR_FILENO);
        close(out_pipe[0]); close(out_pipe[1]);
        close(err_pipe[0]); close(err_pipe[1]);
        close(spawn_errpipe[0]); // keep [1] open with CLOEXEC

        if (chdir(cwd.c_str()) != 0) { bail(errno); }

        for (auto& kv : env_extra) {
            setenv(kv.first.c_str(), kv.second.c_str(), 1);
        }
        std::vector<char*> argv;
        std::vector<std::string> storage(cmd);
        for (auto& s : storage) argv.push_back(s.data());
        argv.push_back(nullptr);
        execvp(argv[0], argv.data());
        // exec returned → it failed; send errno before exit.
        bail(errno);
    }
    close(out_pipe[1]);
    close(err_pipe[1]);
    close(spawn_errpipe[1]);

    // Read from spawn errpipe. On successful exec, the write end was
    // CLOEXEC-closed and we get EOF (n == 0); on failure, we get the errno.
    int child_errno = 0;
    ssize_t errpipe_n = read(spawn_errpipe[0], &child_errno, sizeof(child_errno));
    close(spawn_errpipe[0]);
    if (errpipe_n == sizeof(child_errno)) {
        // Pre-exec failure (chdir/setpgid/execvp). Reap zombie.
        int dummy_status;
        waitpid(pid, &dummy_status, 0);
        close(out_pipe[0]);
        close(err_pipe[0]);
        r.exit_code = -1;
        r.spawn_failed = true;
        r.spawn_error = std::string("subprocess spawn failed: ")
            + strerror(child_errno) + " (errno=" + std::to_string(child_errno) + ")";
        r.stderr_tail = r.spawn_error;
        r.elapsed_seconds = std::chrono::duration<double>(clock_t_::now() - t0).count();
        return r;
    }

    std::string stdout_buf, stderr_buf;
    auto deadline = t0 + std::chrono::milliseconds((long long)(timeout_sec * 1000));
    std::thread t_out([&](){
        char buf[65536];
        ssize_t n;
        while ((n = read(out_pipe[0], buf, sizeof(buf))) > 0) stdout_buf.append(buf, n);
    });
    std::thread t_err([&](){
        char buf[65536];
        ssize_t n;
        while ((n = read(err_pipe[0], buf, sizeof(buf))) > 0) stderr_buf.append(buf, n);
    });

    int status = 0;
    bool reaped = false;
    while (!reaped) {
        pid_t w = waitpid(pid, &status, WNOHANG);
        if (w == pid) { reaped = true; break; }
        if (w < 0 && errno != EINTR) { break; }
        if (clock_t_::now() >= deadline) {
            r.timed_out = true;
            // Defensive: only kill the child's PG if it differs from ours.
            // If both setpgid attempts failed (extremely unlikely), child's
            // pgid would still equal runner's — refuse to signal-suicide,
            // fall back to plain kill(pid) which only hits the child PID.
            pid_t child_pg = getpgid(pid);
            pid_t my_pg = getpgrp();
            if (child_pg > 0 && child_pg != my_pg) {
                killpg(child_pg, SIGKILL);
            } else {
                kill(pid, SIGKILL);
            }
            waitpid(pid, &status, 0);
            reaped = true;
            break;
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    }

    double elapsed = std::chrono::duration<double>(clock_t_::now() - t0).count();
    close(out_pipe[0]);
    close(err_pipe[0]);
    t_out.join();
    t_err.join();

    if (r.timed_out) {
        r.exit_code = -1;
    } else if (WIFEXITED(status)) {
        r.exit_code = WEXITSTATUS(status);
    } else if (WIFSIGNALED(status)) {
        r.exit_code = 128 + WTERMSIG(status);
    } else {
        r.exit_code = -1;
    }
    r.stdout_tail = tail_bytes(stdout_buf, 4096);
    r.stderr_tail = tail_bytes(stderr_buf, 4096);
    r.elapsed_seconds = std::round(elapsed * 10000.0) / 10000.0;
    return r;
}
#else
static SubResult run_subprocess_win(const std::vector<std::string>& cmd, const fs::path& cwd,
                                    const std::map<std::string, std::string>& env_extra,
                                    double timeout_sec) {
    SubResult r;
    r.cmd = cmd;
    r.cwd = cwd.string();

    HANDLE out_rd = NULL, out_wr = NULL, err_rd = NULL, err_wr = NULL;
    SECURITY_ATTRIBUTES sa = { sizeof(sa), NULL, TRUE };
    CreatePipe(&out_rd, &out_wr, &sa, 0);
    CreatePipe(&err_rd, &err_wr, &sa, 0);
    SetHandleInformation(out_rd, HANDLE_FLAG_INHERIT, 0);
    SetHandleInformation(err_rd, HANDLE_FLAG_INHERIT, 0);

    // Build UTF-16 cmdline. CreateProcessA uses ANSI codepage (GBK on zh-CN
    // Windows) which mangles non-ASCII paths; CreateProcessW takes UTF-16
    // directly and works for any path the user can type.
    auto utf8_to_wide = [](const std::string& s) -> std::wstring {
        if (s.empty()) return std::wstring();
        int n = MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(),
                                    nullptr, 0);
        std::wstring w(n, L'\0');
        MultiByteToWideChar(CP_UTF8, 0, s.data(), (int)s.size(),
                            w.data(), n);
        return w;
    };

    // Mirror Python's subprocess.list2cmdline() rules so that CommandLineToArgvW
    // recovers the original argv. Critical points:
    //   * Each run of N backslashes followed by a `"` becomes 2N+1 backslashes + \"
    //   * Each run of N backslashes immediately before the closing `"` becomes 2N
    //   * Backslashes elsewhere are left untouched.
    auto quote_arg = [](const std::wstring& wa, std::wstring& out) {
        out.push_back(L'"');
        size_t i = 0;
        while (i < wa.size()) {
            size_t bs = 0;
            while (i < wa.size() && wa[i] == L'\\') { ++bs; ++i; }
            if (i == wa.size()) {
                // Trailing backslashes → double them so the closing quote remains a delimiter.
                for (size_t k = 0; k < bs * 2; ++k) out.push_back(L'\\');
            } else if (wa[i] == L'"') {
                // N backslashes + " → 2N+1 backslashes + \"
                for (size_t k = 0; k < bs * 2 + 1; ++k) out.push_back(L'\\');
                out.push_back(L'"');
                ++i;
            } else {
                for (size_t k = 0; k < bs; ++k) out.push_back(L'\\');
                out.push_back(wa[i]);
                ++i;
            }
        }
        out.push_back(L'"');
    };

    std::wstring cmdline_w;
    for (auto& a : cmd) {
        if (!cmdline_w.empty()) cmdline_w.push_back(L' ');
        quote_arg(utf8_to_wide(a), cmdline_w);
    }

    // Wide env block. Inherit parent (W variant), drop overrides, append ours.
    // Format: KEY=VAL\0KEY=VAL\0\0
    std::wstring env_block_w;
    LPWCH parent = GetEnvironmentStringsW();
    if (parent) {
        for (LPWCH p = parent; *p; ) {
            std::wstring kv(p);
            size_t eq = kv.find(L'=');
            if (eq != std::wstring::npos) {
                std::string k_utf8;
                int cb = WideCharToMultiByte(CP_UTF8, 0, kv.data(), (int)eq,
                                             nullptr, 0, nullptr, nullptr);
                k_utf8.resize(cb);
                WideCharToMultiByte(CP_UTF8, 0, kv.data(), (int)eq,
                                    k_utf8.data(), cb, nullptr, nullptr);
                if (env_extra.find(k_utf8) == env_extra.end()) {
                    env_block_w.append(kv);
                    env_block_w.push_back(L'\0');
                }
            }
            p += kv.size() + 1;
        }
        FreeEnvironmentStringsW(parent);
    }
    for (auto& kv : env_extra) {
        env_block_w.append(utf8_to_wide(kv.first));
        env_block_w.push_back(L'=');
        env_block_w.append(utf8_to_wide(kv.second));
        env_block_w.push_back(L'\0');
    }
    env_block_w.push_back(L'\0');

    STARTUPINFOW si{}; si.cb = sizeof(si);
    si.dwFlags = STARTF_USESTDHANDLES;
    si.hStdOutput = out_wr;
    si.hStdError  = err_wr;
    si.hStdInput  = GetStdHandle(STD_INPUT_HANDLE);
    PROCESS_INFORMATION pi{};

    auto t0 = clock_t_::now();
    std::wstring cwd_w = cwd.wstring();
    BOOL ok = CreateProcessW(NULL, cmdline_w.data(), NULL, NULL, TRUE,
        CREATE_NEW_PROCESS_GROUP | CREATE_UNICODE_ENVIRONMENT,
        env_block_w.data(), cwd_w.c_str(), &si, &pi);
    CloseHandle(out_wr);
    CloseHandle(err_wr);
    if (!ok) {
        CloseHandle(out_rd); CloseHandle(err_rd);
        r.exit_code = -1;
        r.spawn_failed = true;
        r.spawn_error = "CreateProcessW failed: " + std::to_string(GetLastError());
        r.stderr_tail = r.spawn_error;
        return r;
    }

    std::string stdout_buf, stderr_buf;
    std::thread t_out([&]() {
        char buf[65536]; DWORD n = 0;
        while (ReadFile(out_rd, buf, sizeof(buf), &n, NULL) && n > 0) stdout_buf.append(buf, n);
    });
    std::thread t_err([&]() {
        char buf[65536]; DWORD n = 0;
        while (ReadFile(err_rd, buf, sizeof(buf), &n, NULL) && n > 0) stderr_buf.append(buf, n);
    });

    DWORD wait_result = WaitForSingleObject(pi.hProcess, (DWORD)(timeout_sec * 1000));
    if (wait_result == WAIT_TIMEOUT) {
        r.timed_out = true;
        TerminateProcess(pi.hProcess, 1);
        WaitForSingleObject(pi.hProcess, 2000);
    }

    DWORD exit_code = 0;
    GetExitCodeProcess(pi.hProcess, &exit_code);
    double elapsed = std::chrono::duration<double>(clock_t_::now() - t0).count();

    CloseHandle(out_rd);
    CloseHandle(err_rd);
    t_out.join();
    t_err.join();
    CloseHandle(pi.hProcess);
    CloseHandle(pi.hThread);

    r.exit_code = r.timed_out ? -1 : (int)exit_code;
    r.stdout_tail = tail_bytes(stdout_buf, 4096);
    r.stderr_tail = tail_bytes(stderr_buf, 4096);
    r.elapsed_seconds = std::round(elapsed * 10000.0) / 10000.0;
    return r;
}
#endif

static SubResult run_subprocess(const std::vector<std::string>& cmd, const fs::path& cwd,
                                const std::map<std::string, std::string>& env_extra,
                                double timeout_sec) {
#ifdef _WIN32
    return run_subprocess_win(cmd, cwd, env_extra, timeout_sec);
#else
    return run_subprocess_posix(cmd, cwd, env_extra, timeout_sec);
#endif
}

// ===========================================================================
// 8. Case evaluation
// ===========================================================================

struct CaseEval {
    std::string case_name;
    fs::path case_dir;
    std::vector<std::string> input_files;
    std::shared_ptr<Json> expected;
    SubResult sub;
    std::shared_ptr<Json> output_layout;
    std::shared_ptr<Json> checks;
    bool pass_ = false;
    std::string grade = "FAIL";
    double elapsed_seconds = 0.0;
    std::shared_ptr<Json> error;
};

static unsigned long getpid_or_pid() {
#ifdef _WIN32
    return GetCurrentProcessId();
#else
    return getpid();
#endif
}

static std::string rand_hex(int n_bytes) {
    static thread_local std::mt19937_64 gen(
        std::chrono::high_resolution_clock::now().time_since_epoch().count() ^ getpid_or_pid());
    static const char hex[] = "0123456789abcdef";
    std::string s(n_bytes * 2, '\0');
    for (int i = 0; i < n_bytes; i++) {
        unsigned int v = gen() & 0xFF;
        s[2*i]   = hex[(v >> 4) & 0xF];
        s[2*i+1] = hex[v & 0xF];
    }
    return s;
}

static double round1(double n) { return std::round(n * 10) / 10.0; }

static std::shared_ptr<Json> make_error(const std::string& cat, const std::string& msg,
                                        std::shared_ptr<Json> ctx) {
    return jobj({{"category", jstr(cat)}, {"message", jstr(msg)}, {"context", ctx}});
}

static CaseEval evaluate_case(const fs::path& solution_dir,
                              const std::shared_ptr<Json>& manifest,
                              const fs::path& case_dir, const fs::path& work_root,
                              const ValidatorEngine& engine) {
    CaseEval c;
    c.case_name = case_dir.filename().string();
    c.case_dir = case_dir;
    c.input_files = engine.input_file_paths(case_dir);

    auto expected_path = case_dir / "expected.json";

    c.sub.cmd = {};
    c.sub.cwd = solution_dir.string();
    c.sub.exit_code = -1;

    // Required fixtures are validator-driven: every declared input file + expected.json.
    std::vector<std::string> required_names = engine.input_file_names();
    required_names.push_back("expected.json");
    std::vector<std::string> missing_fixtures;
    for (auto& name : required_names) {
        if (!fs::exists(case_dir / name)) missing_fixtures.push_back(name);
    }
    if (!missing_fixtures.empty()) {
        std::string joined;
        for (size_t i = 0; i < missing_fixtures.size(); ++i) {
            if (i) joined += ", ";
            joined += missing_fixtures[i];
        }
        c.error = make_error("RUNNER_INTERNAL_ERROR",
            "missing fixture(s) under " + case_dir.string() + ": " + joined,
            jobj({{"caseDir", jstr(case_dir.string())}}));
        return c;
    }

    std::ifstream ef(expected_path);
    std::ostringstream ess; ess << ef.rdbuf();
    try {
        c.expected = parse_json(ess.str());
    } catch (std::exception& e) {
        c.error = make_error("RUNNER_INTERNAL_ERROR",
            std::string("parse expected.json: ") + e.what(), jnull());
        return c;
    }

    std::map<std::string, double> thresholds;
    auto& t = c.expected->get("gradeThresholds");
    if (!t->is_object()) {
        c.error = make_error("RUNNER_INTERNAL_ERROR",
            "expected.json missing 'gradeThresholds' object",
            jobj({{"expectedPath", jstr(expected_path.string())}}));
        return c;
    }
    std::vector<std::string> missing;
    for (auto key : {"S", "A", "B", "C", "D"}) {
        auto& v = t->get(key);
        if (!v->is_number()) { missing.emplace_back(key); }
        else { thresholds[key] = v->n; }
    }
    if (!missing.empty()) {
        auto missing_arr = Json::Array_();
        for (auto& m : missing) missing_arr->arr.push_back(jstr(m));
        std::string msg = "expected.json gradeThresholds missing keys: [";
        for (size_t i = 0; i < missing.size(); ++i) {
            if (i) msg += ",";
            msg += missing[i];
        }
        msg += "]";
        c.error = make_error("RUNNER_INTERNAL_ERROR", msg,
            jobj({{"missing", missing_arr},
                  {"expectedPath", jstr(expected_path.string())}}));
        return c;
    }
    double hard_timeout = c.expected->get("hardTimeoutSec")->is_number()
        ? c.expected->get("hardTimeoutSec")->n : 600.0;
    auto dims = engine.expected_dimensions();
    uint32_t expected_w = dims.first, expected_h = dims.second;

    auto count_res = engine.derive_expected_count(c.expected, case_dir);
    if (!count_res.second.empty()) {
        c.error = make_error("RUNNER_INTERNAL_ERROR",
            std::string("could not derive expected output count: ") + count_res.second,
            jobj({{"caseDir", jstr(case_dir.string())},
                  {"error", jstr(count_res.second)}}));
        return c;
    }
    int64_t expected_count = count_res.first;

    // build cmd
    std::string entrypoint;
    auto& ep_win = manifest->get("entrypointWin");
    auto& ep_lin = manifest->get("entrypoint");
    if (is_windows() && ep_win->is_string()) entrypoint = ep_win->s;
    else if (ep_lin->is_string()) entrypoint = ep_lin->s;
    else {
        c.error = make_error("RUNNER_INTERNAL_ERROR", "manifest.entrypoint required", jnull());
        return c;
    }
    std::string language = manifest->get("language")->is_string()
        ? manifest->get("language")->s : "binary";
    std::vector<std::string> cmd;
    try {
        cmd = build_cmd(language, solution_dir, entrypoint);
    } catch (std::exception& e) {
        c.error = make_error("RUNNER_INTERNAL_ERROR", e.what(), jnull());
        return c;
    }

    auto case_out = work_root / rand_hex(8);
    fs::create_directories(case_out);
    auto case_out_abs = fs::absolute(case_out);

    for (auto& a : engine.build_input_args(case_dir)) cmd.push_back(a);
    cmd.push_back(engine.output_dir_flag());
    cmd.push_back(case_out_abs.string());
    auto& extra_args = manifest->get("args");
    if (extra_args->is_array()) {
        for (auto& a : extra_args->arr) if (a->is_string()) cmd.push_back(a->s);
    }

    std::map<std::string, std::string> env_extra;
    auto& env_obj = manifest->get("env");
    if (env_obj->is_object()) {
        for (auto& kv : env_obj->obj) if (kv.second->is_string()) env_extra[kv.first] = kv.second->s;
    }
    env_extra["DXF2PNG_CACHE_DIR"] = case_out_abs.string();

    c.sub = run_subprocess(cmd, solution_dir, env_extra, hard_timeout);
    c.elapsed_seconds = c.sub.elapsed_seconds;

    auto fail = [&](const std::string& cat, const std::string& msg, std::shared_ptr<Json> ctx,
                    std::shared_ptr<Json> output_layout = nullptr) {
        c.output_layout = output_layout ? output_layout : jnull();
        c.checks = jnull();
        c.pass_ = false;
        c.grade = "FAIL";
        c.error = make_error(cat, msg, ctx);
        return c;
    };

    if (c.sub.spawn_failed) {
        auto cmd_arr = Json::Array_();
        for (auto& s : c.sub.cmd) cmd_arr->arr.push_back(jstr(s));
        return fail("SUBPROCESS_SPAWN_FAILED",
            "failed to spawn subprocess: " + c.sub.spawn_error,
            jobj({{"spawnError", jstr(c.sub.spawn_error)},
                  {"cmd", cmd_arr}}));
    }
    if (c.sub.timed_out) {
        char buf[64]; std::snprintf(buf, sizeof(buf), "exceeded %.0fs hard timeout", hard_timeout);
        return fail("SUBPROCESS_TIMEOUT", buf,
            jobj({{"hardTimeoutSec", jnum(hard_timeout)}}));
    }
    if (c.sub.exit_code != 0) {
        return fail("SUBPROCESS_NONZERO_EXIT",
            "exit code " + std::to_string(c.sub.exit_code),
            jobj({{"exitCode", jnum(c.sub.exit_code)}}));
    }

    // timestamp subdir
    std::vector<fs::path> subdirs;
    for (auto& e : fs::directory_iterator(case_out)) {
        if (e.is_directory()) subdirs.push_back(e.path());
    }
    std::shared_ptr<Json> output_layout = jobj({
        {"outputDir", jstr(case_out_abs.string())},
        {"subdirCount", jnum((double)subdirs.size())},
        {"timestampSubdir", subdirs.size() == 1
            ? jstr(subdirs[0].filename().string()) : jnull()},
    });
    if (subdirs.empty()) {
        return fail("OUTPUT_DIR_MISSING",
            "no subdir was created under --output-dir; expected exactly 1",
            jobj({{"subdirCount", jnum(0)}}), output_layout);
    }
    if (subdirs.size() != 1) {
        return fail("OUTPUT_DIR_TOO_MANY_SUBDIRS",
            "expected exactly 1 subdir under --output-dir, found " + std::to_string(subdirs.size()),
            jobj({{"subdirCount", jnum((double)subdirs.size())}}), output_layout);
    }
    auto& ts_dir = subdirs[0];

    auto out_json_path = ts_dir / engine.manifest_filename();
    if (!fs::exists(out_json_path)) {
        return fail(engine.error_code("missing"),
            engine.manifest_filename() + " not found in timestamp subdir",
            jobj({{"timestampSubdir", jstr(ts_dir.filename().string())}}), output_layout);
    }
    std::ifstream of(out_json_path);
    std::ostringstream oss; oss << of.rdbuf();
    std::shared_ptr<Json> out_manifest;
    try {
        out_manifest = parse_json(oss.str());
    } catch (std::exception& e) {
        return fail(engine.error_code("parseError"),
            std::string("malformed JSON: ") + e.what(),
            jobj({{"parseError", jstr(e.what())}}), output_layout);
    }
    auto schema_errs = engine.validate_manifest_schema(out_manifest);
    if (!schema_errs.empty()) {
        std::shared_ptr<Json> arr = Json::Array_();
        for (size_t i = 0; i < std::min<size_t>(schema_errs.size(), 10); i++) {
            arr->arr.push_back(jstr(schema_errs[i]));
        }
        return fail(engine.error_code("schema"),
            std::to_string(schema_errs.size()) + " field violation(s)",
            jobj({{"violations", arr}}), output_layout);
    }

    auto pngs = engine.list_output_files(ts_dir);
    if ((int64_t)pngs.size() != expected_count) {
        return fail(engine.error_code("count"),
            "output file count " + std::to_string(pngs.size()) + " != expected " + std::to_string(expected_count),
            jobj({{"actual", jnum((double)pngs.size())},
                  {"expected", jnum((double)expected_count)}}), output_layout);
    }

    bool skip_dim_check = (expected_w == 0 && expected_h == 0);
    auto details = Json::Array_();
    for (auto& p : pngs) {
        std::string name = p.filename().string();
        auto fc = engine.check_output_file(p);
        if (!fc.err.empty()) {
            return fail(engine.error_code("format"),
                name + ": " + fc.err,
                jobj({{"file", jstr(name)}, {"error", jstr(fc.err)}}), output_layout);
        }
        bool ok = skip_dim_check || (fc.w == expected_w && fc.h == expected_h);
        details->arr.push_back(jobj({
            {"file", jstr(name)},
            {"width", jnum(fc.w)},
            {"height", jnum(fc.h)},
            {"ok", jbool(ok)},
        }));
        if (!ok) {
            auto actual = Json::Array_();
            actual->arr.push_back(jnum(fc.w));
            actual->arr.push_back(jnum(fc.h));
            return fail(engine.error_code("dimensions"),
                name + " is " + std::to_string(fc.w) + "x" + std::to_string(fc.h)
                    + ", expected " + std::to_string(expected_w) + "x" + std::to_string(expected_h),
                jobj({{"file", jstr(name)}, {"actual", actual}}), output_layout);
        }
    }

    auto counters = engine.validate_counters(out_manifest, expected_count);
    int64_t md_succeeded = counters.succeeded;
    int64_t md_failed = counters.failed;
    if (!counters.ok) {
        return fail(engine.error_code("counters"),
            counters.msg.empty() ? "manifest counters mismatch" : counters.msg,
            jobj({{"succeeded", jnum((double)md_succeeded)},
                  {"failed", jnum((double)md_failed)},
                  {"expectedSucceeded", jnum((double)expected_count)}}),
            output_layout);
    }

    c.output_layout = output_layout;
    c.grade = grade_from_elapsed(c.elapsed_seconds, thresholds);
    c.pass_ = true;
    c.error = nullptr;
    c.checks = jobj({
        {"exitCodeZero",    jobj({{"ok", jbool(true)}, {"actual", jnum(0)}, {"expected", jnum(0)}})},
        {"hasTimestampDir", jobj({{"ok", jbool(true)}, {"actual", jnum(1)}, {"expected", jnum(1)}})},
        {"hasOutputJson",   jobj({{"ok", jbool(true)}})},
        {"outputJsonValid", jobj({{"ok", jbool(true)}})},
        {"pngCount",        jobj({{"ok", jbool(true)},
                                  {"actual", jnum((double)pngs.size())},
                                  {"expected", jnum((double)expected_count)}})},
        {"pngDimensions",   jobj({{"ok", jbool(true)},
                                  {"expectedWidth", jnum(expected_w)},
                                  {"expectedHeight", jnum(expected_h)},
                                  {"details", details}})},
        {"manifestSucceeded", jobj({{"ok", jbool(true)},
                                    {"actual", jnum((double)md_succeeded)},
                                    {"expected", jnum((double)expected_count)}})},
        {"manifestFailed",    jobj({{"ok", jbool(true)},
                                    {"actual", jnum((double)md_failed)},
                                    {"expected", jnum(0)}})},
    });
    return c;
}

// ===========================================================================
// 9. Aggregate + report
// ===========================================================================

static std::shared_ptr<Json> case_to_json(const CaseEval& c) {
    auto sub_json = jobj({
        {"cmd", [&](){
            auto a = Json::Array_();
            for (auto& s : c.sub.cmd) a->arr.push_back(jstr(s));
            return a;
        }()},
        {"cwd", jstr(c.sub.cwd)},
        {"exitCode", jnum(c.sub.exit_code)},
        {"timedOut", jbool(c.sub.timed_out)},
        {"stdoutTail", jstr(c.sub.stdout_tail)},
        {"stderrTail", jstr(c.sub.stderr_tail)},
        {"elapsedSeconds", jnum(round1(c.sub.elapsed_seconds))},
    });
    return jobj({
        {"caseName", jstr(c.case_name)},
        {"caseDir", jstr(c.case_dir.string())},
        {"inputFiles", [&](){
            auto a = Json::Array_();
            for (auto& s : c.input_files) a->arr.push_back(jstr(s));
            return a;
        }()},
        {"expected", c.expected ? c.expected : jobj({})},
        {"subprocess", sub_json},
        {"outputLayout", c.output_layout ? c.output_layout : jobj({})},
        {"checks", c.checks ? c.checks : jobj({})},
        {"pass", jbool(c.pass_)},
        {"grade", jstr(c.grade)},
        {"elapsedSeconds", jnum(round1(c.elapsed_seconds))},
        {"error", c.error ? c.error : jnull()},
    });
}

static std::shared_ptr<Json> aggregate(const std::vector<CaseEval>& cases,
                                       const std::shared_ptr<Json>& manifest) {
    bool any_fail = false;
    for (auto& c : cases) if (!c.pass_) { any_fail = true; break; }

    std::string final_grade;
    std::string reason;
    if (any_fail) {
        final_grade = "FAIL";
        for (auto& c : cases) {
            if (!c.pass_) {
                std::string cat = "unknown";
                if (c.error && c.error->get("category")->is_string())
                    cat = c.error->get("category")->s;
                reason = c.case_name + " failed: " + cat;
                break;
            }
        }
    } else {
        int worst = 0;
        for (auto& c : cases) worst = std::max(worst, grade_rank(c.grade));
        final_grade = rank_grade(worst);
        reason = "worst grade across all cases";
    }

    bool unfamiliar = manifest->get("unfamiliarLanguage")->is_bool()
        && manifest->get("unfamiliarLanguage")->b;

    std::shared_ptr<Json> base = jnull(), final_score = jnull(), fail_msg = jnull();
    int64_t bonus = 0;
    if (final_grade == "FAIL") {
        fail_msg = jstr(FAIL_MESSAGE_CN);
    } else {
        base = base_score(final_grade);
        bonus = unfamiliar ? 20 : 0;
        if (base->is_number()) final_score = jnum((int64_t)base->n + bonus);
    }

    auto per_case = Json::Array_();
    for (auto& c : cases) per_case->arr.push_back(jstr(c.grade));
    int passed = 0, failed = 0;
    for (auto& c : cases) (c.pass_ ? passed : failed)++;

    return jobj({
        {"totalCases", jnum(cases.size())},
        {"passedCases", jnum(passed)},
        {"failedCases", jnum(failed)},
        {"perCaseGrades", per_case},
        {"finalGrade", jstr(final_grade)},
        {"finalGradeReason", jstr(reason)},
        {"baseScore", base},
        {"unfamiliarLanguage", jbool(unfamiliar)},
        {"unfamiliarLanguageBonus", jnum(bonus)},
        {"finalScore", final_score},
        {"failMessage", fail_msg},
    });
}

// ===========================================================================
// 10. Cache cleanup + setup
// ===========================================================================

static void clean_caches(const fs::path& root) {
    if (!fs::exists(root)) return;
    // Two-phase: collect paths first, then delete. Avoids
    // recursive_directory_iterator invalidation when removing while iterating.
    std::vector<fs::path> dirs_to_remove;
    std::vector<fs::path> files_to_remove;
    try {
        for (auto it = fs::recursive_directory_iterator(root,
                fs::directory_options::skip_permission_denied);
             it != fs::recursive_directory_iterator(); ++it) {
            std::error_code ec;
            const auto& p = it->path();
            std::string name = p.filename().string();
            bool is_dir = it->is_directory(ec);
            bool is_file = it->is_regular_file(ec);
            if (is_dir && name == "__pycache__") {
                dirs_to_remove.push_back(p);
                it.disable_recursion_pending();
            } else if (is_file) {
                if (name.size() >= 6 && name.substr(name.size() - 6) == ".cache") {
                    files_to_remove.push_back(p);
                } else if (name.size() >= 16
                    && name.substr(name.size() - 16) == "dxf2png-cache-v2") {
                    files_to_remove.push_back(p);
                }
            }
        }
    } catch (const fs::filesystem_error&) {
        // Best-effort: even if traversal aborts, delete what we collected so far.
    }
    for (auto& p : files_to_remove) { std::error_code ec; fs::remove(p, ec); }
    for (auto& p : dirs_to_remove)  { std::error_code ec; fs::remove_all(p, ec); }
}

struct SetupOut { double elapsed_seconds = 0.0; std::string err; };

static SetupOut run_setup(const fs::path& solution_dir, const std::shared_ptr<Json>& manifest) {
    std::string key = is_windows() ? "setupWin" : "setup";
    std::string rel;
    if (manifest->get(key)->is_string()) rel = manifest->get(key)->s;
    else if (manifest->get("setup")->is_string()) rel = manifest->get("setup")->s;
    if (rel.empty()) return {};
    auto path = solution_dir / rel;
    if (!fs::exists(path)) {
        return {0.0, "setup script declared but not found: " + path.string()};
    }
    std::vector<std::string> cmd;
    if (is_windows()) {
        std::string ext = path.extension().string();
        std::transform(ext.begin(), ext.end(), ext.begin(),
                       [](unsigned char c){ return std::tolower(c); });
        if (ext == ".cmd" || ext == ".bat") cmd = {"cmd", "/c", path.string()};
        else if (ext == ".ps1") cmd = {"powershell", "-NoProfile", "-ExecutionPolicy",
                                        "Bypass", "-File", path.string()};
        else cmd = {"bash", path.string()};
    } else {
        cmd = {"bash", path.string()};
    }
    double setup_timeout = 600.0;
    auto& timeout_v = manifest->get("setupTimeoutSec");
    if (timeout_v->is_number() && timeout_v->n > 0) setup_timeout = timeout_v->n;
    auto r = run_subprocess(cmd, solution_dir, {}, setup_timeout);
    if (r.timed_out) {
        return {r.elapsed_seconds,
            "setup timed out (>" + std::to_string((long long)setup_timeout) + "s)"};
    }
    if (r.exit_code != 0) {
        return {r.elapsed_seconds,
            "setup exited " + std::to_string(r.exit_code) + "; stderr tail: " + r.stderr_tail};
    }
    return {r.elapsed_seconds, ""};
}

// ===========================================================================
// 11. CLI + main
// ===========================================================================

struct CliArgs {
    fs::path solution;
    fs::path cases;
    std::string task = "001-dxf-region-export";
    std::vector<std::string> case_filter;
    fs::path report = "report.json";
    fs::path work_dir;
    bool keep_output = false;
    bool verbose = false;
};

static CliArgs parse_args(int argc, char** argv) {
    CliArgs a;
    for (int i = 1; i < argc; i++) {
        std::string arg = argv[i];
        auto next = [&]() -> std::string {
            if (i + 1 >= argc) { std::cerr << "error: " << arg << " requires a value\n"; std::exit(2); }
            return argv[++i];
        };
        if (arg == "--solution") a.solution = next();
        else if (arg == "--cases") a.cases = next();
        else if (arg == "--task") a.task = next();
        else if (arg == "--case") a.case_filter.push_back(next());
        else if (arg == "--report") a.report = next();
        else if (arg == "--work-dir") a.work_dir = next();
        else if (arg == "--keep-output") a.keep_output = true;
        else if (arg == "--verbose" || arg == "-v") a.verbose = true;
        else if (arg == "--help" || arg == "-h") {
            std::cout << "AI MiniTask · C++ runner v" << RUNNER_VERSION << "\n";
            std::cout << "Usage: runner --solution PATH [--cases DIR] [--task ID] [--case NAME ...]\n";
            std::cout << "              [--report PATH] [--work-dir DIR] [--keep-output] [--verbose]\n";
            std::exit(0);
        }
        else {
            std::cerr << "error: unknown arg: " << arg << "\n";
            std::exit(2);
        }
    }
    if (a.solution.empty()) { std::cerr << "error: --solution required\n"; std::exit(2); }
    return a;
}

static fs::path resolve_cases_root(const CliArgs& a, const fs::path& solution_dir) {
    if (!a.cases.empty()) return fs::absolute(a.cases);
    fs::path here = fs::current_path();
    for (auto& root : {here, here / "..",
                        solution_dir.parent_path().empty()
                          ? here : solution_dir.parent_path() / ".."}) {
        auto cand = root / "tasks" / a.task / "inputs";
        if (fs::exists(cand)) return fs::absolute(cand);
    }
    std::cerr << "error: cannot locate cases root for task " << a.task << "; pass --cases\n";
    std::exit(2);
}

static std::string iso_utc_now() {
    auto t = std::time(nullptr);
    std::tm tm{};
#ifdef _WIN32
    gmtime_s(&tm, &t);
#else
    gmtime_r(&t, &tm);
#endif
    char buf[32];
    std::strftime(buf, sizeof(buf), "%Y-%m-%dT%H:%M:%SZ", &tm);
    return buf;
}

int main(int argc, char** argv) {
    CliArgs a = parse_args(argc, argv);
    fs::path solution_dir = fs::absolute(a.solution);
    fs::path manifest_path = solution_dir / "manifest.json";
    if (!fs::exists(manifest_path)) {
        std::cerr << "error: " << manifest_path << " not found\n";
        return 2;
    }

    std::ifstream mf(manifest_path);
    std::ostringstream ms; ms << mf.rdbuf();
    std::shared_ptr<Json> manifest;
    try {
        manifest = parse_json(ms.str());
    } catch (std::exception& e) {
        std::cerr << "error: parse manifest.json: " << e.what() << "\n";
        return 2;
    }

    fs::path cases_root = resolve_cases_root(a, solution_dir);
    fs::path repo_root = cases_root.parent_path().parent_path().parent_path();
    ValidatorEngine engine;
    try {
        engine = ValidatorEngine::load_for_task(a.task, repo_root);
    } catch (const std::exception& e) {
        std::cerr << "error: load validator.json: " << e.what() << "\n";
        return 2;
    }
    std::vector<fs::path> case_dirs;
    for (auto& e : fs::directory_iterator(cases_root)) {
        if (e.is_directory()) case_dirs.push_back(e.path());
    }
    std::sort(case_dirs.begin(), case_dirs.end());
    if (!a.case_filter.empty()) {
        case_dirs.erase(std::remove_if(case_dirs.begin(), case_dirs.end(),
            [&](const fs::path& p){
                return std::find(a.case_filter.begin(), a.case_filter.end(),
                                 p.filename().string()) == a.case_filter.end();
            }), case_dirs.end());
    }
    if (case_dirs.empty()) {
        std::cerr << "error: no cases under " << cases_root << "\n";
        return 2;
    }

    fs::path work_root = a.work_dir.empty()
        ? fs::temp_directory_path() / ("ai-minitask-cpp-" + rand_hex(6))
        : a.work_dir;
    fs::create_directories(work_root);

    std::string started_at = iso_utc_now();
    auto started_mono = clock_t_::now();

    auto setup = run_setup(solution_dir, manifest);
    if (!setup.err.empty()) std::cerr << "warning: " << setup.err << "\n";

    std::vector<CaseEval> results;
    for (auto& cd : case_dirs) {
        clean_caches(cases_root);
        if (a.verbose) std::cerr << "[runner] evaluating case=" << cd.filename().string() << "\n";
        auto r = evaluate_case(solution_dir, manifest, cd, work_root, engine);
        if (a.verbose) {
            std::cerr << "[runner]   pass=" << (r.pass_?"true":"false")
                      << " grade=" << r.grade
                      << " elapsed=" << r.elapsed_seconds << "s\n";
        }
        results.push_back(std::move(r));
    }

    std::string finished_at = iso_utc_now();
    double total_elapsed = std::chrono::duration<double>(clock_t_::now() - started_mono).count();
    auto summary = aggregate(results, manifest);

    auto report = jobj({
        {"schemaVersion", jstr(REPORT_SCHEMA_VERSION)},
        {"task", jstr(a.task)},
        {"runner", jobj({
            {"language", jstr("cpp")},
            {"version", jstr(RUNNER_VERSION)},
            {"implementation", jstr(fs::absolute(argv[0]).string())},
        })},
        {"solution", jobj({
            {"path", jstr(solution_dir.string())},
            {"language", manifest->get("language")},
            {"entrypoint", manifest->get("entrypoint")},
            {"entrypointWin", manifest->get("entrypointWin")},
            {"manifestRaw", manifest},
        })},
        {"startedAt", jstr(started_at)},
        {"finishedAt", jstr(finished_at)},
        {"totalElapsedSeconds", jnum(round1(total_elapsed))},
        {"setupElapsedSeconds", jnum(round1(setup.elapsed_seconds))},
        {"cases", [&](){
            auto a2 = Json::Array_();
            for (auto& c : results) a2->arr.push_back(case_to_json(c));
            return a2;
        }()},
        {"summary", summary},
    });

    std::ofstream rep(a.report);
    if (!rep) { std::cerr << "error: cannot open report " << a.report << "\n"; return 1; }
    rep << json_pretty(report);
    rep.close();

    std::string final_grade = summary->get("finalGrade")->is_string()
        ? summary->get("finalGrade")->s : "?";
    bool has_final_score = summary->get("finalScore")->is_number();
    int64_t bonus = summary->get("unfamiliarLanguageBonus")->is_number()
        ? (int64_t)summary->get("unfamiliarLanguageBonus")->n : 0;

    std::cout << "\nAI MiniTask · C++ Runner v" << RUNNER_VERSION << "\n";
    std::cout << "Task        : " << a.task << "\n";
    std::cout << "Solution    : " << solution_dir.string() << "\n";
    std::cout << "Cases       : [";
    for (size_t i = 0; i < case_dirs.size(); i++) {
        if (i) std::cout << ", ";
        std::cout << "\"" << case_dirs[i].filename().string() << "\"";
    }
    std::cout << "]\n";
    std::cout << "Final grade : " << final_grade << "\n";
    if (has_final_score) {
        std::cout << "Final score : " << (int64_t)summary->get("finalScore")->n;
        if (bonus > 0) std::cout << " (+" << bonus << " unfamiliar-language bonus)";
        std::cout << "\n";
    } else if (summary->get("failMessage")->is_string()) {
        std::cout << "Result      : " << summary->get("failMessage")->s << "\n";
    }
    std::cout << "Report      : " << fs::absolute(a.report).string() << "\n\n";

    if (!a.keep_output && a.work_dir.empty()) {
        std::error_code ec; fs::remove_all(work_root, ec);
    }
    return final_grade == "FAIL" ? 1 : 0;
}
