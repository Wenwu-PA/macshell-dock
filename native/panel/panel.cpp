#include <QPainterPath>
#include <malloc.h>
#include <csignal>
#include <fcntl.h>
#include <QSocketNotifier>
#include <QGuiApplication>
#include <QQmlApplicationEngine>
#include <QQmlContext>
#include <QQuickWindow>
#include <QQuickPaintedItem>
#include <QQuickImageProvider>
#include <QProcess>
#include <QFileSystemWatcher>
#include <QDirIterator>
#include <QPainter>
#include <QTimer>
#include <QIcon>
#include <QScreen>
#include <QLocalSocket>
#include <QtDBus>
#include <LayerShellQt/Window>
#include <QtGui/qguiapplication_platform.h>
#include <qpa/qplatformwindow_p.h>
#include <wayland-client.h>
#include <sys/mman.h>
#include <unistd.h>
#include "foreign.h"
#include "export.h"
#include "background.h"
#undef signals
#include <glib.h>
#define signals Q_SIGNALS
using Layer = LayerShellQt::Window;
using Wayland = QNativeInterface::QWaylandApplication;
using Handle = zwlr_foreign_toplevel_handle_v1;
using Manager = zwlr_foreign_toplevel_manager_v1;
using Export = hyprland_toplevel_export_manager_v1;
using Frame = hyprland_toplevel_export_frame_v1;
static Export *exporter = nullptr;
static wl_shm *shm = nullptr;
static ext_background_effect_manager_v1 *effects = nullptr;
static bool blurSupported = false;
static int wakePipe[2];
static void shutdownRequest(int) {
    const char byte = 1;
    auto ignored = ::write(wakePipe[1], &byte, 1);
    (void)ignored;
}
static QString dir() { return QCoreApplication::applicationDirPath(); }

class Job : public QObject, public QQmlParserStatus {
    Q_OBJECT
    Q_INTERFACES(QQmlParserStatus)
    Q_PROPERTY(QStringList command MEMBER command)
    Q_PROPERTY(bool running READ running WRITE setRunning NOTIFY changed)
    QProcess p;
    QStringList command;
    bool ready = false, want = false;
    QByteArray partial, out, err;
    void drain() {
        QByteArray bytes = p.readAllStandardOutput();
        if (command.contains("macdock-icons") || command.value(0).endsWith("macdock-icons") ||
            command.value(0) == "inotifywait") {
            partial += bytes;
            int n;
            while ((n = partial.indexOf('\n')) >= 0) {
                auto s = partial.left(n);
                partial.remove(0, n + 1);
                emit line(QString::fromUtf8(s));
            }
        } else
            out += bytes;
    }
    void finish(int code, int status) {
        drain();
        err += p.readAllStandardError();
        want = false;
        emit changed();
        emit finished(QString::fromUtf8(out), QString::fromUtf8(err));
        emit exited(code, status);
    }

  public:
    Job() {
        connect(&p, &QProcess::started, this, &Job::started);
        connect(&p, &QProcess::readyReadStandardOutput, this, &Job::drain);
        connect(&p, &QProcess::readyReadStandardError, this, [this] { err += p.readAllStandardError(); });
        connect(&p, &QProcess::finished, this, &Job::finish);
        connect(&p, &QProcess::errorOccurred, this, [this](auto e) {
            if (e == QProcess::FailedToStart)
                finish(-1, 1);
        });
    }
    ~Job() {
        p.disconnect(this);
        if (p.state() != QProcess::NotRunning) {
            p.closeWriteChannel();
            if (!p.waitForFinished(100)) {
                p.terminate();
                p.waitForFinished(250);
            }
        }
    }
    void classBegin() override {}
    void componentComplete() override {
        ready = true;
        if (want)
            start();
    }
    bool running() const { return want; }
    void start() {
        partial.clear();
        out.clear();
        err.clear();
        p.start(command.value(0), command.mid(1));
    }
    void setRunning(bool b) {
        if (want == b)
            return;
        want = b;
        emit changed();
        if (ready) {
            if (b)
                start();
            else
                p.terminate();
        }
    }
    Q_INVOKABLE void write(QString s) { p.write(s.toUtf8()); }
  signals:
    void changed();
    void started();
    void exited(int code, int status);
    void line(QString data);
    void finished(QString out, QString err);
};

class FileView : public QObject, public QQmlParserStatus {
    Q_OBJECT
    Q_INTERFACES(QQmlParserStatus)
    Q_PROPERTY(QString path MEMBER path)
    Q_PROPERTY(bool watchChanges MEMBER watch)
    Q_PROPERTY(bool printErrors MEMBER verbose)
    QString path, data;
    bool watch = true, verbose = false;
    QFileSystemWatcher watcher;
    QTimer timer;

  public:
    void classBegin() override {}
    void componentComplete() override {
        timer.setSingleShot(true);
        connect(&timer, &QTimer::timeout, this, &FileView::fileChanged);
        auto change = [this] { timer.start(40); };
        connect(&watcher, &QFileSystemWatcher::fileChanged, this, change);
        connect(&watcher, &QFileSystemWatcher::directoryChanged, this, [this, change] {
            if (!watcher.files().contains(path) && QFile::exists(path))
                change();
        });
        if (watch)
            watcher.addPath(QFileInfo(path).absolutePath());
        QTimer::singleShot(0, this, &FileView::reload);
    }
    Q_INVOKABLE QString text() { return data; }
    Q_INVOKABLE void reload() {
        QFile f(path);
        if (!f.open(QIODevice::ReadOnly)) {
            emit loadFailed();
            return;
        }
        if (watch && !watcher.files().contains(path))
            watcher.addPath(path);
        data = QString::fromUtf8(f.readAll());
        emit loaded();
    }
  signals:
    void loaded();
    void fileChanged();
    void loadFailed();
};
class Icons : public QQuickImageProvider {
  public:
    Icons() : QQuickImageProvider(QQuickImageProvider::Pixmap) {}
    QPixmap requestPixmap(const QString &id, QSize *size, const QSize &requested) override {
        auto icon = QIcon::fromTheme(QUrl::fromPercentEncoding(id.section('?', 0, 0).toUtf8()));
        auto p = icon.pixmap(requested.isValid() ? requested : QSize(128, 128));
        *size = p.size();
        return p;
    }
};
class Model : public QObject {
    Q_OBJECT
    Q_PROPERTY(QVariantList values MEMBER values NOTIFY valuesChanged)
  public:
    QVariantList values;
  signals:
    void valuesChanged();
};
class Apps : public Model {
    QFileSystemWatcher watcher;
    QTimer reload;

  public:
    QHash<QString, QVariantMap> index;
    Apps() {
        reload.setSingleShot(true);
        auto schedule = [this] { reload.start(200); };
        connect(&watcher, &QFileSystemWatcher::directoryChanged, this, schedule);
        connect(&watcher, &QFileSystemWatcher::fileChanged, this, schedule);
        connect(&reload, &QTimer::timeout, this, &Apps::scan);
        scan();
    }
    void scan() {
        QSet<QString> seen;
        index.clear();
        values.clear();
        auto roots = QStandardPaths::standardLocations(QStandardPaths::ApplicationsLocation);
        roots << QDir::homePath() + "/.local/share/flatpak/exports/share/applications"
              << "/var/lib/flatpak/exports/share/applications";
        roots.removeDuplicates();
        for (auto base : roots) {
            if (!watcher.directories().contains(base))
                watcher.addPath(base);
            QDirIterator it(base, {"*.desktop"}, QDir::Files, QDirIterator::Subdirectories);
            while (it.hasNext()) {
                auto path = it.next();
                QString id = QDir(base).relativeFilePath(path).chopped(8).replace('/', '-');
                if (seen.contains(id))
                    continue;
                seen.insert(id);
                if (!watcher.files().contains(path))
                    watcher.addPath(path);
                auto file = g_key_file_new();
                g_key_file_load_from_file(file, QFile::encodeName(path).constData(), G_KEY_FILE_NONE,
                                          nullptr);
                auto field = [file](const char *k) {
                    char *p = g_key_file_get_locale_string(file, "Desktop Entry", k, nullptr, nullptr);
                    QString s = QString::fromUtf8(p);
                    g_free(p);
                    return s;
                };
                if (field("Type") == "Application" && field("Hidden").toLower() != "true") {
                    QVariantMap entry{{"id", id},
                                      {"name", field("Name")},
                                      {"icon", field("Icon")},
                                      {"startupClass", field("StartupWMClass")}};
                    index.insert(id, entry);
                    values.append(entry);
                }
                g_key_file_free(file);
            }
        }
        emit valuesChanged();
    }
};
class Client : public QObject {
    Q_OBJECT
    Q_PROPERTY(QString appId MEMBER appId NOTIFY changed)
    Q_PROPERTY(QString title MEMBER title NOTIFY changed)
    Q_PROPERTY(bool activated MEMBER activated NOTIFY changed)
    Q_PROPERTY(QString address MEMBER address NOTIFY geometryChanged)
    Q_PROPERTY(QVariantMap lastIpcObject MEMBER info NOTIFY geometryChanged)
  public:
    QString appId, title, address;
    bool activated = false;
    QVariantMap info;
    Handle *handle = nullptr;
    ~Client() {
        if (handle)
            zwlr_foreign_toplevel_handle_v1_destroy(handle);
    }
    Q_INVOKABLE void activate() {
        auto seat = qGuiApp->nativeInterface<Wayland>()->seat();
        if (handle && seat)
            zwlr_foreign_toplevel_handle_v1_activate(handle, seat);
    }
    Q_INVOKABLE void close() {
        if (handle)
            zwlr_foreign_toplevel_handle_v1_close(handle);
    }
  signals:
    void changed();
    void geometryChanged();
};
#include "capture.inc"
#include "surface.inc"
class Host : public Model {
    Q_OBJECT
    Q_PROPERTY(QStringList iconCommand READ iconCommand CONSTANT)
    Q_PROPERTY(bool compare MEMBER compare CONSTANT)
    Q_PROPERTY(QString theme READ theme NOTIFY themeChanged)
    Q_PROPERTY(int panelCount READ panelCount NOTIFY panelsChanged)
    Manager *manager = nullptr;
    Apps &apps;
    QLocalSocket events;
    QTimer reconnect;
    QFileSystemWatcher themeFiles;
    QTimer themeDelay;
    bool querying = false, again = false;
    void refreshTheme() {
        auto path = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) +
                    "/quickshell/MacDock/shell.qml";
        if (!themeFiles.files().contains(path))
            themeFiles.addPath(path);
        QFile file(path);
        if (!file.open(QIODevice::ReadOnly))
            return;
        for (auto line : file.readAll().split('\n'))
            if (line.startsWith("//@ pragma IconTheme ")) {
                auto updated = QString::fromUtf8(line.mid(21).trimmed());
                if (!updated.isEmpty() && theme() != updated) {
                    QIcon::setThemeName(updated);
                    emit themeChanged();
                }
                break;
            }
    }
    void query(const QByteArray &what, std::function<void(QByteArray)> done) {
        auto socket = new QLocalSocket(this);
        auto finish = [socket, done] {
            if (socket->property("answered").toBool())
                return;
            socket->setProperty("answered", true);
            done(socket->isOpen() ? socket->readAll() : QByteArray());
            socket->deleteLater();
        };
        connect(socket, &QLocalSocket::connected, socket, [socket, what] {
            socket->write("j/" + what);
            socket->flush();
        });
        connect(socket, &QLocalSocket::disconnected, socket, finish);
        connect(socket, &QLocalSocket::errorOccurred, socket, [finish](auto error) {
            if (error != QLocalSocket::PeerClosedError)
                finish();
        });
        QTimer::singleShot(2000, socket, finish);
        socket->connectToServer(env("XDG_RUNTIME_DIR") + "/hypr/" + env("HYPRLAND_INSTANCE_SIGNATURE") +
                                "/.socket.sock");
    }

    QList<QPointer<QQuickWindow>> panels;
    bool preview;
    void listen() {
        events.connectToServer(qEnvironmentVariable("XDG_RUNTIME_DIR") + "/hypr/" +
                               qEnvironmentVariable("HYPRLAND_INSTANCE_SIGNATURE") + "/.socket2.sock");
    }
    void add(Handle *handle) {
        auto c = new Client;
        c->setParent(this);
        c->handle = handle;
        static const zwlr_foreign_toplevel_handle_v1_listener hooks = {
            [](void *d, Handle *, const char *v) { static_cast<Client *>(d)->title = QString::fromUtf8(v); },
            [](void *d, Handle *, const char *v) { static_cast<Client *>(d)->appId = QString::fromUtf8(v); },
            [](void *, Handle *, wl_output *) {},
            [](void *, Handle *, wl_output *) {},
            [](void *d, Handle *, wl_array *a) {
                auto c = static_cast<Client *>(d);
                c->activated = false;
                auto p = (uint32_t *)a->data;
                for (size_t i = 0; i < a->size / 4; ++i)
                    if (p[i] == ZWLR_FOREIGN_TOPLEVEL_HANDLE_V1_STATE_ACTIVATED)
                        c->activated = true;
            },
            [](void *d, Handle *) {
                auto c = static_cast<Client *>(d);
                auto h = static_cast<Host *>(c->parent());
                emit c->changed();
                auto v = QVariant::fromValue(c);
                if (!h->values.contains(v)) {
                    h->values.append(v);
                    emit h->valuesChanged();
                }
            },
            [](void *d, Handle *) {
                auto c = static_cast<Client *>(d);
                auto h = static_cast<Host *>(c->parent());
                h->values.removeAll(QVariant::fromValue(c));
                zwlr_foreign_toplevel_handle_v1_destroy(c->handle);
                c->handle = nullptr;
                emit h->valuesChanged();
                QTimer::singleShot(1500, c, &QObject::deleteLater);
            },
            [](void *, Handle *, Handle *) {}};
        zwlr_foreign_toplevel_handle_v1_add_listener(handle, &hooks, c);
    }

  public:
    bool compare;
    Host(Apps &a, bool test, bool shots) : apps(a), preview(test), compare(shots) {
        auto display = qGuiApp->nativeInterface<Wayland>()->display();
        auto registry = wl_display_get_registry(display);
        static const wl_registry_listener reg = {
            [](void *d, wl_registry *r, uint32_t name, const char *type, uint32_t v) {
                auto h = static_cast<Host *>(d);
                if (!strcmp(type, "zwlr_foreign_toplevel_manager_v1")) {
                    h->manager = (Manager *)wl_registry_bind(
                        r, name, &zwlr_foreign_toplevel_manager_v1_interface, qMin(v, 3u));
                    static const zwlr_foreign_toplevel_manager_v1_listener events = {
                        [](void *d, Manager *, Handle *c) { static_cast<Host *>(d)->add(c); },
                        [](void *, Manager *) {}};
                    zwlr_foreign_toplevel_manager_v1_add_listener(h->manager, &events, h);
                } else if (!strcmp(type, "hyprland_toplevel_export_manager_v1") && v >= 2)
                    exporter = (Export *)wl_registry_bind(r, name,
                                                          &hyprland_toplevel_export_manager_v1_interface, 2);
                else if (!strcmp(type, "wl_shm"))
                    shm = (wl_shm *)wl_registry_bind(r, name, &wl_shm_interface, 1);
                else if (!strcmp(type, "ext_background_effect_manager_v1")) {
                    effects = (ext_background_effect_manager_v1 *)wl_registry_bind(
                        r, name, &ext_background_effect_manager_v1_interface, 1);
                    static const ext_background_effect_manager_v1_listener caps = {
                        [](void *, ext_background_effect_manager_v1 *, uint32_t flags) {
                            blurSupported = flags & EXT_BACKGROUND_EFFECT_MANAGER_V1_CAPABILITY_BLUR;
                        }};
                    ext_background_effect_manager_v1_add_listener(effects, &caps, nullptr);
                }
            },
            [](void *, wl_registry *, uint32_t) {}};
        wl_registry_add_listener(registry, &reg, this);
        wl_display_roundtrip(display);
        wl_registry_destroy(registry);
        wl_display_roundtrip(display);
        wl_display_roundtrip(display);
        if (!manager)
            qFatal("No foreign toplevel manager");
        themeDelay.setSingleShot(true);
        connect(&themeFiles, &QFileSystemWatcher::fileChanged, this, [this] { themeDelay.start(120); });
        connect(&themeDelay, &QTimer::timeout, this, &Host::refreshTheme);
        refreshTheme();
        reconnect.setSingleShot(true);
        connect(&reconnect, &QTimer::timeout, this, &Host::listen);
        connect(&events, &QLocalSocket::readyRead, this, [this] {
            while (events.canReadLine()) {
                auto l = events.readLine().trimmed();
                int i = l.indexOf(">>");
                if (i < 0)
                    continue;
                emit rawEvent(
                    {{"name", QString::fromUtf8(l.left(i))}, {"data", QString::fromUtf8(l.mid(i + 2))}});
            }
        });
        connect(&events, &QLocalSocket::disconnected, this, [this] { reconnect.start(1000); });
        connect(&events, &QLocalSocket::errorOccurred, this, [this] { reconnect.start(1000); });
        listen();
    }
    QString theme() const { return QIcon::themeName(); }
    Q_INVOKABLE void refresh() {
        if (querying) {
            again = true;
            return;
        }
        querying = true;
        query("monitors", [this](auto monitors) {
            query("clients", [this, monitors](auto clients) {
                querying = false;
                if (monitors.trimmed().startsWith('[') && clients.trimmed().startsWith('[')) {
                    emit snapshot(QString::fromUtf8(monitors), QString::fromUtf8(clients));
                } else
                    qWarning() << "Invalid compositor snapshot";
                if (again) {
                    again = false;
                    refresh();
                }
            });
        });
    }
    static bool detached(QStringList args) {
        if (args.isEmpty())
            return false;
        QString program = args.takeFirst();
        QProcess job;
        job.setWorkingDirectory(QDir::homePath());
        auto env = QProcessEnvironment::systemEnvironment();
        env.remove("QT_QUICK_CONTROLS_STYLE");
        job.setProcessEnvironment(env);
        if (QFile::exists("/usr/bin/systemd-run") && qEnvironmentVariableIsSet("INVOCATION_ID")) {
            args.prepend(program);
            args = QStringList{"--user", "--scope", "--quiet", "--collect", "--"} + args;
            program = "/usr/bin/systemd-run";
        }
        job.setProgram(program);
        job.setArguments(args);
        return job.startDetached();
    }
    Q_INVOKABLE bool launch(QString id) {
        if (preview)
            return true;
        if (!apps.index.contains(id))
            return false;
        return detached({"gtk-launch", "--", id});
    }
    QStringList iconCommand() const { return {dir() + "/macdock-icons", dir() + "/shell.qml"}; }
    int panelCount() const {
        int n = 0;
        for (auto w : panels)
            if (w && w->isExposed())
                n++;
        return n;
    }
    Q_INVOKABLE QString env(QString k) { return qEnvironmentVariable(k.toUtf8().constData()); }
    Q_INVOKABLE QVariant byId(QString k) {
        return apps.index.contains(k) ? QVariant(apps.index[k]) : QVariant();
    }
    Q_INVOKABLE QVariant heuristicLookup(QString k) {
        for (auto v : apps.values) {
            auto id = v.toMap()["id"].toString();
            if (id.compare(k, Qt::CaseInsensitive) == 0 || id.endsWith("." + k, Qt::CaseInsensitive))
                return v;
        }
        return {};
    }
    Q_INVOKABLE QString iconPath(QString name, QVariant fallback = QVariant()) {
        if (!QIcon::hasThemeIcon(name)) {
            if (fallback.metaType().id() == QMetaType::Bool)
                return {};
            name = fallback.toString();
        }
        return "image://desktop/" + QUrl::toPercentEncoding(name) +
               "?theme=" + QUrl::toPercentEncoding(theme());
    }
    Q_INVOKABLE void execDetached(QStringList args) {
        if (!preview)
            detached(args);
    }
    Q_INVOKABLE void geometry(QVariantList list) {
        QSet<QString> assigned;
        for (auto v : values) {
            auto c = v.value<Client *>();
            QVariantMap match;
            for (auto entry : list) {
                auto obj = entry.toMap();
                auto addr = obj["address"].toString();
                if (assigned.contains(addr) || obj["class"].toString() != c->appId)
                    continue;
                if (addr == c->address) {
                    match = obj;
                    break;
                }
                if (match.isEmpty() && obj["title"].toString() == c->title)
                    match = obj;
            }
            c->info = match;
            c->address = match["address"].toString();
            assigned.insert(c->address);
            emit c->geometryChanged();
        }
    }
    Q_INVOKABLE void dispatch(QString cmd) {
        if (preview)
            return;
        auto s = new QLocalSocket(this);
        connect(s, &QLocalSocket::connected, s, [s, cmd] {
            s->write(("/dispatch " + cmd).toUtf8());
            s->flush();
        });
        connect(s, &QLocalSocket::disconnected, s, &QObject::deleteLater);
        QTimer::singleShot(1000, s, &QObject::deleteLater);
        s->connectToServer(env("XDG_RUNTIME_DIR") + "/hypr/" + env("HYPRLAND_INSTANCE_SIGNATURE") +
                           "/.socket.sock");
    }
    Q_INVOKABLE void configure(QQuickWindow *w, QString name, bool tear, QQuickItem *mask, QQuickItem *blur) {
        auto layer = Layer::get(w);
        for (auto screen : qGuiApp->screens())
            if (screen->name() == name) {
                w->setScreen(screen);
                layer->setScreen(screen);
                break;
            }
        layer->setScope(preview ? "macdock-native-test" : tear ? "macdock-drag" : "macdock");
        auto anchors = Layer::Anchors(Layer::AnchorLeft) | Layer::AnchorRight | Layer::AnchorBottom;
        if (tear)
            anchors |= Layer::AnchorTop;
        layer->setAnchors(anchors);
        layer->setKeyboardInteractivity(Layer::KeyboardInteractivityNone);
        layer->setLayer(tear ? Layer::LayerOverlay : Layer::LayerTop);
        layer->setExclusiveZone(tear ? -1 : 0);
        w->setFlags(Qt::FramelessWindowHint |
                    ((tear || preview) ? Qt::WindowTransparentForInput : Qt::WindowFlags()));
        w->setMask(QRegion(-1, -1, 1, 1));
        if (!tear) {
            panels.append(w);
            new Surface(w, mask, blur, preview);
        }
    }
    Q_INVOKABLE void adjust(QQuickWindow *w, int zone, bool overlay) {
        auto layer = Layer::get(w);
        layer->setExclusiveZone(preview ? 0 : zone);
        layer->setLayer(overlay ? Layer::LayerOverlay : Layer::LayerTop);
    }
  signals:
    void snapshot(QString monitors, QString clients);
    void themeChanged();
    void rawEvent(QVariantMap event);
    void panelsChanged();
};
#include "exercise.inc"
class Api : public QObject {
    Q_OBJECT
    Q_CLASSINFO("D-Bus Interface", "org.macshell.MacDock")
  public:
    QObject *root = nullptr;
  public slots:
    QString health() {
        QVariant value;
        QMetaObject::invokeMethod(root, "health", Q_RETURN_ARG(QVariant, value));
        return value.toString();
    }
    void settings() { QMetaObject::invokeMethod(root, "settings"); }
    void toggle() { QMetaObject::invokeMethod(root, "toggle"); }
    void stop() { QMetaObject::invokeMethod(root, "stop", Qt::QueuedConnection); }
    void capture(bool on) { QMetaObject::invokeMethod(root, "capture", Q_ARG(QVariant, QVariant(on))); }
};
static int command(const QStringList &args) {
    QString service = "org.macshell.MacDock";
    auto bus = QDBusConnection::sessionBus();
    auto method = args.at(1);
    if (method == "status")
        method = "health";
    if (!QStringList{"health", "settings", "toggle", "stop", "capture"}.contains(method))
        return 6;
    auto req = QDBusMessage::createMethodCall(service, "/Dock", service, method);
    req.setAutoStartService(false);
    if (method == "capture")
        req << (args.value(2) == "true");
    auto reply = bus.call(req, QDBus::Block, 3000);
    if (reply.type() != QDBusMessage::ReplyMessage)
        return 7;
    if (!reply.arguments().isEmpty())
        QTextStream(stdout) << reply.arguments().first().toString() << Qt::endl;
    return 0;
}

int main(int argc, char **argv) {
    qputenv("QT_QUICK_CONTROLS_STYLE", "Basic");
    if (argc >= 2 && !QByteArray(argv[1]).startsWith("--")) {
        QCoreApplication cli(argc, argv);
        return command(cli.arguments());
    }
    QGuiApplication app(argc, argv);
    QCoreApplication::addLibraryPath(dir() + "/lib/qt6/plugins");

    app.setQuitOnLastWindowClosed(false);
    app.setDesktopFileName("macdock");
    auto args = app.arguments();
    bool compare = args.contains("--compare"), exerciseMode = args.contains("--exercise"),
         test = compare || exerciseMode || args.contains("--test");
    if (exerciseMode && !qEnvironmentVariableIsSet("MACDOCK_TEST_PROFILE"))
        return 25;
    QString service = "org.macshell.MacDock";
    auto bus = QDBusConnection::sessionBus();
    if (!test && !bus.registerService(service))
        return 2;
    QFile source(dir() + "/shell.qml");
    if (!source.open(QIODevice::ReadOnly))
        return 1;
    for (auto line : source.readAll().split('\n'))
        if (line.startsWith("//@ pragma IconTheme "))
            QIcon::setThemeName(QString::fromUtf8(line.mid(21).trimmed()));
    qmlRegisterType<Job>("Dock.Native", 1, 0, "Job");
    qmlRegisterType<FileView>("Dock.Native", 1, 0, "FileView");
    qmlRegisterType<ScreencopyView>("Dock.Native", 1, 0, "ScreencopyView");
    Apps apps;
    Host host(apps, test || qEnvironmentVariableIsSet("MACDOCK_IPC_TEST"), compare);
    QQmlApplicationEngine engine;
    engine.addImageProvider("desktop", new Icons);
    engine.rootContext()->setContextProperty("host", &host);
    engine.rootContext()->setContextProperty("apps", &apps);
    engine.load(QUrl::fromLocalFile(dir() + "/shell.qml"));
    if (engine.rootObjects().isEmpty())
        return 3;
    Api api;
    api.root = engine.rootObjects().first();
    if (!test && !bus.registerObject("/Dock", &api, QDBusConnection::ExportAllSlots))
        return 4;
    QTimer::singleShot(2500, &engine, [&] {
        engine.collectGarbage();
        engine.trimComponentCache();
        malloc_trim(0);
    });
    if (exerciseMode)
        return exercise(host);
    if (pipe2(wakePipe, O_NONBLOCK | O_CLOEXEC))
        return 8;
    QSocketNotifier quitSignal(wakePipe[0], QSocketNotifier::Read);
    QObject::connect(&quitSignal, &QSocketNotifier::activated, &api, [&] {
        quitSignal.setEnabled(false);
        api.stop();
        QTimer::singleShot(2000, &app, &QCoreApplication::quit);
    });
    std::signal(SIGTERM, shutdownRequest);
    std::signal(SIGINT, shutdownRequest);
    if (test) {
        QTimer::singleShot(2400, &app, [&] {
            qInfo() << api.health() << "blur" << blurSupported << "export" << bool(exporter);
            if (!QJsonDocument::fromJson(api.health().toUtf8()).object()["ready"].toBool())
                app.exit(5);
        });
        QTimer::singleShot(compare ? 8200 : qEnvironmentVariableIntValue("DOCK_SECONDS") * 1000 + 4500, &app,
                           &QCoreApplication::quit);
    }
    const auto status = app.exec();
    std::signal(SIGTERM, SIG_DFL);
    std::signal(SIGINT, SIG_DFL);
    return status;
}
#include "panel.moc"
