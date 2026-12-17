// MacDock icon lookup service. Same line-delimited JSON contract as icon_resolver.py.
#include <algorithm>
#include <chrono>
#include <climits>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <glib.h>
#include <iostream>
#include <json-c/json.h>
#include <map>
#include <memory>
#include <poll.h>
#include <set>
#include <sstream>
#include <sys/inotify.h>
#include <sys/stat.h>
#include <tuple>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;
using namespace std;
using Clock = chrono::steady_clock;
using Json = json_object;
using Paths = vector<fs::path>;
using Strings = vector<string>;

string str(const char *s) { return s ? s : ""; }
string take(char *s) {
    string result = str(s);
    g_free(s);
    return result;
}
string fold(const string &s) { return take(g_utf8_casefold(s.c_str(), -1)); }
string get(Json *j, const char *k) { return str(json_object_get_string(json_object_object_get(j, k))); }
void send(Json *j) {
    cout << json_object_to_json_string_ext(j, JSON_C_TO_STRING_PLAIN) << endl;
    json_object_put(j);
}
Strings split(const string &s, char delimiter = ',') {
    Strings result;
    istringstream input(s);
    for (string p; getline(input, p, delimiter);) {
        g_strstrip(p.data());
        if (p[0])
            result.emplace_back(p.c_str());
    }
    return result;
}
struct Ini {
    GKeyFile *file = g_key_file_new();
    explicit Ini(const fs::path &path) {
        g_key_file_load_from_file(file, path.c_str(), G_KEY_FILE_NONE, nullptr);
    }
    ~Ini() { g_key_file_free(file); }
    string value(const string &group, const char *key) {
        return take(g_key_file_get_value(file, group.c_str(), key, nullptr));
    }
};
string revision(const fs::path &p) {
    struct stat s{};
    if (stat(p.c_str(), &s))
        return {};
    auto ns = [](timespec t) { return to_string(t.tv_sec * 1000000000LL + t.tv_nsec); };
    return to_string(s.st_dev) + "-" + to_string(s.st_ino) + "-" + ns(s.st_mtim) + "-" + ns(s.st_ctim) + "-" +
           to_string(s.st_size);
}
string uri(const fs::path &p) {
    if (p.empty())
        return {};
    string result = "file://";
    for (unsigned char c : p.native()) {
        if (g_ascii_isalnum(c) || strchr("/-._~", c))
            result += c;
        else {
            char buf[4];
            snprintf(buf, sizeof(buf), "%%%02X", c);
            result += buf;
        }
    }
    return result + "?macdock-revision=" + revision(p);
}

// Monitor existing directories, or the first missing component of a future path.
struct Watch {
    int fd = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    bool fallback = fd < 0;
    map<int, set<string>> names;
    set<fs::path> scanned;
    ~Watch() {
        if (fd >= 0)
            close(fd);
    }
    void add(fs::path p) {
        if (fd < 0 || p.empty() || !scanned.insert(p).second)
            return;
        error_code ec;
        string name;
        while (!fs::is_directory(p, ec) && p != p.parent_path()) {
            name = p.filename();
            p = p.parent_path();
        }
        int wd = inotify_add_watch(fd, p.c_str(),
                                   IN_CLOSE_WRITE | IN_ATTRIB | IN_MOVE | IN_CREATE | IN_DELETE |
                                       IN_DELETE_SELF | IN_MOVE_SELF);
        if (wd < 0)
            fallback = true;
        else
            names[wd].insert(name);
    }
    bool changed() {
        alignas(inotify_event) char buffer[65536];
        bool result = false;
        for (ssize_t n; (n = read(fd, buffer, sizeof buffer)) > 0;) {
            for (ssize_t i = 0; i < n;) {
                auto e = reinterpret_cast<inotify_event *>(buffer + i);
                auto it = names.find(e->wd);
                if (!e->len ||
                    (it != names.end() && (it->second.contains("") || it->second.contains(e->name))))
                    result = true;
                i += sizeof(*e) + e->len;
            }
        }
        return result;
    }
};
struct Entry {
    string id, icon, wm, flatpak;
};
struct Directory {
    string name;
    long low, high;
};
struct Theme {
    vector<Directory> dirs;
    Strings parents;
};
struct Catalog {
    Watch watch;
    Paths roots, icons;
    vector<Entry> entries;
    map<string, Theme> themes;
    map<tuple<string, string, string, int>, fs::path> cache;
    Catalog() {
        fs::path home = g_get_home_dir();
        roots.emplace_back(g_get_user_data_dir());
        for (auto d = g_get_system_data_dirs(); *d; ++d)
            if (fs::path(*d).is_absolute())
                roots.emplace_back(*d);
        for (fs::path p : Paths{home / ".local/share/flatpak/exports/share", "/var/lib/flatpak/exports/share",
                                "/usr/local/share", "/usr/share"})
            if (find(roots.begin(), roots.end(), p) == roots.end())
                roots.push_back(p);
        icons.push_back(home / ".icons");
        set<string> seen;
        for (auto &root : roots) {
            icons.push_back(root / "icons");
            auto base = root / "applications";
            watch.add(base);
            error_code ec;
            fs::recursive_directory_iterator it(base, fs::directory_options::skip_permission_denied, ec), end;
            for (; it != end; it.increment(ec)) {
                if (it->is_directory(ec)) {
                    watch.add(it->path());
                    continue;
                }
                if (it->path().extension() != ".desktop" || !it->is_regular_file(ec))
                    continue;
                string id = it->path().lexically_relative(base).replace_extension();
                replace(id.begin(), id.end(), '/', '-');
                if (!seen.insert(id).second)
                    continue;
                Ini file(it->path());
                auto field = [&](auto key) { return file.value("Desktop Entry", key); };
                if (field("Type") == "Application" && fold(field("Hidden")) != "true")
                    entries.push_back({id, field("Icon"), field("StartupWMClass"), field("X-Flatpak")});
            }
        }
    }
    string lookup(const string &id, const string &fallback) {
        for (auto &e : entries)
            if (e.id == id)
                return e.icon;
        if (id.ends_with(".desktop"))
            for (auto &e : entries)
                if (e.id + ".desktop" == id)
                    return e.icon;
        auto target = fold(id);
        if (!target.empty())
            for (auto field : {&Entry::id, &Entry::wm, &Entry::flatpak}) {
                Entry *match = nullptr;
                for (auto &e : entries)
                    if (fold(e.*field) == target) {
                        if (match) {
                            match = nullptr;
                            break;
                        }
                        match = &e;
                    }
                if (match)
                    return match->icon;
            }
        return fallback;
    }
    Theme &load(const string &name) {
        auto [it, fresh] = themes.try_emplace(name);
        Theme &theme = it->second;
        if (!fresh)
            return theme;
        for (auto &base : icons) {
            auto path = base / name / "index.theme";
            watch.add(path);
            Ini file(path);
            auto val = [&](auto k) { return file.value("Icon Theme", k); };
            for (auto &p : split(val("Inherits")))
                theme.parents.push_back(p);
            for (auto &dir : split(val("Directories") + "," + val("ScaledDirectories"))) {
                fs::path relative(dir);
                if (relative.is_absolute() || find(relative.begin(), relative.end(), "..") != relative.end())
                    continue;
                try {
                    auto number = [&](auto k, int def) {
                        auto v = file.value(dir, k);
                        return v.empty() ? def : stoi(v);
                    };
                    long scale = number("Scale", 1), size = number("Size", 48);
                    auto type = file.value(dir, "Type");
                    long delta = (type.empty() || type == "Threshold") ? number("Threshold", 2) : 0;
                    long lo = type == "Scalable" ? number("MinSize", size) : size - delta;
                    long hi = type == "Scalable" ? number("MaxSize", size) : size + delta;
                    if (scale > 0 && scale < 65536)
                        theme.dirs.push_back({dir, lo * scale, hi * scale});
                } catch (const logic_error &) {
                    continue;
                }
            }
        }
        if (name == "hicolor") {
            for (int n : {16, 22, 24, 32, 48, 64, 96, 128, 256, 512})
                theme.dirs.push_back({to_string(n) + "x" + to_string(n) + "/apps", n, n});
            for (auto d : {"scalable/apps", "symbolic/apps"})
                theme.dirs.push_back({d, 64, 64});
        }
        return theme;
    }
    static constexpr const char *extensions[] = {".svg", ".png", ".xpm"};
    fs::path themed(const string &icon, const string &name, int size, set<string> &seen) {
        if (name.empty() || name == "." || name == ".." || name.find('/') != string::npos ||
            !seen.insert(name).second)
            return {};
        auto &theme = load(name);
        tuple<long, size_t, int> best{LONG_MAX, 0, 0};
        fs::path winner;
        for (auto &dir : theme.dirs) {
            long distance = max({dir.low - size, size - dir.high, 0L});
            for (size_t i = 0; i < icons.size(); i++) {
                if (distance > std::get<0>(best))
                    break;
                auto base = icons[i] / name / dir.name;
                watch.add(base);
                error_code ec;
                if (!fs::is_directory(base, ec))
                    continue;
                for (int ext = 0; ext < 3; ext++) {
                    auto score = tuple(distance, i, ext);
                    if (score >= best)
                        break;
                    auto p = base / (icon + extensions[ext]);
                    if (fs::is_regular_file(p, ec)) {
                        best = score;
                        winner = p;
                        break;
                    }
                }
            }
        }
        if (!winner.empty())
            return winner;
        for (auto &parent : theme.parents)
            if (parent != "hicolor") {
                auto p = themed(icon, parent, size, seen);
                if (!p.empty())
                    return p;
            }
        return {};
    }
    fs::path resolve(string icon, const string &theme, int size) {
        string suffix = fold(fs::path(icon).extension());
        bool known = find(begin(extensions), end(extensions), suffix) != end(extensions);
        error_code ec;
        if (icon.starts_with('/')) {
            watch.add(icon);
            return known && fs::is_regular_file(icon, ec) ? fs::path(icon) : fs::path();
        }
        if (icon.empty() || icon.find('/') != string::npos)
            return {};
        if (known)
            icon.resize(icon.size() - suffix.size());
        set<string> visited;
        auto hit = themed(icon, theme, size, visited);
        if (hit.empty())
            hit = themed(icon, "hicolor", size, visited);
        if (!hit.empty())
            return hit;
        Paths dirs = icons;
        for (auto &root : roots)
            dirs.push_back(root / "pixmaps");
        for (auto &d : dirs) {
            watch.add(d);
            for (auto ext : extensions)
                if (fs::is_regular_file(d / (icon + ext), ec))
                    return d / (icon + ext);
        }
        return {};
    }
    void reply(Json *request, const string &defaultTheme) {
        Json *out = json_object_new_object(), *results = json_object_new_object();
        json_object_object_add(out, "generation",
                               json_object_get(json_object_object_get(request, "generation")));
        json_object_object_add(out, "icons", results);
        auto items = json_object_object_get(request, "items");
        auto theme = get(request, "theme");
        if (theme.empty())
            theme = defaultTheme;
        auto sizeField = json_object_object_get(request, "size");
        int size = sizeField ? json_object_get_int(sizeField) : 64;
        if (json_object_is_type(items, json_type_array))
            for (size_t i = 0; i < min<size_t>(512, json_object_array_length(items)); i++) {
                auto item = json_object_array_get_idx(items, i);
                string id = get(item, "appId"), icon = get(item, "icon");
                if (cache.size() >= 4096)
                    cache.clear();
                auto [it, fresh] = cache.try_emplace(make_tuple(id, icon, theme, size));
                auto &path = it->second;
                if (fresh || path.empty() || revision(path).empty()) {
                    path = resolve(lookup(id, icon), theme, size);
                    if (!path.empty()) {
                        watch.add(path);
                        error_code ec;
                        auto target = fs::canonical(path, ec);
                        if (!ec)
                            watch.add(target);
                    }
                }
                json_object_object_add(results, get(item, "key").c_str(),
                                       json_object_new_string(uri(path).c_str()));
            }
        send(out);
    }
};

int main(int argc, char **argv) {
    string theme = "hicolor", line, buffer;
    ifstream shell(argc > 1 ? argv[1] : "shell.qml");
    while (getline(shell, line))
        if (line.starts_with("//@ pragma IconTheme ")) {
            theme = line.substr(21);
            break;
        }
    unique_ptr<Catalog> catalog;
    bool dirty = false, notified = false;
    auto due = Clock::time_point::max();
    while (true) {
        pollfd fds[] = {{STDIN_FILENO, POLLIN, 0}, {catalog ? catalog->watch.fd : -1, POLLIN, 0}};
        int timeout = catalog && catalog->watch.fallback && !notified ? 10000 : -1;
        if (dirty && !notified)
            timeout =
                clamp<long>(chrono::duration_cast<chrono::milliseconds>(due - Clock::now()).count(), 0, 150);
        int ready = poll(fds, 2, timeout);
        if (ready < 0) {
            if (errno == EINTR)
                continue;
            return 1;
        }
        if (fds[1].revents && catalog->watch.changed()) {
            dirty = true;
            due = Clock::now() + chrono::milliseconds(150);
        }
        if (fds[0].revents) {
            char chunk[65536];
            auto n = read(STDIN_FILENO, chunk, sizeof chunk);
            if (n <= 0)
                return 0;
            buffer.append(chunk, n);
            for (size_t pos; (pos = buffer.find('\n')) != string::npos;) {
                auto request = json_tokener_parse(buffer.substr(0, pos).c_str());
                buffer.erase(0, pos + 1);
                if (!request) {
                    cout << "{\"error\":\"invalid request\"}" << endl;
                    continue;
                }
                if (!catalog || dirty)
                    catalog = make_unique<Catalog>();
                dirty = notified = false;
                catalog->reply(request, theme);
                json_object_put(request);
            }
        }
        if (!notified && ((dirty && Clock::now() >= due) || (!ready && !dirty))) {
            dirty = notified = true;
            cout << "{\"changed\":true}" << endl;
        }
    }
}
