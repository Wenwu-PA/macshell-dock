class Surface : public QObject {
    using Native = QNativeInterface::Private::QWaylandWindow;
    ext_background_effect_surface_v1 *effect = nullptr;
    QRegion previous;
    void reset() {
        if (effect)
            ext_background_effect_surface_v1_destroy(effect);
        effect = nullptr;
        previous = {};
    }

  public:
    Surface(QQuickWindow *w, QQuickItem *mask, QQuickItem *body, bool preview) : QObject(w) {
        auto native = w->nativeInterface<Native>();
        if (native)
            connect(native, &Native::surfaceDestroyed, this, &Surface::reset);
        connect(
            w, &QQuickWindow::frameSwapped, this,
            [this, w, mask = QPointer(mask), body = QPointer(body), preview] {
                if (!mask || !body)
                    return;
                if (!preview) {
                    QRegion input(mask->mapRectToScene(mask->boundingRect()).toAlignedRect());
                    if (input.isEmpty())
                        input = QRegion(-1, -1, 1, 1);
                    if (input != w->mask()) {
                        w->setMask(input);
                        w->update();
                    }
                }
                auto native = w->nativeInterface<Native>();
                if (!blurSupported || !native || !native->surface())
                    return;
                auto rect = body->mapRectToScene(body->boundingRect()).toAlignedRect();
                QPainterPath path;
                int radius = body->property("corner").toInt();
                if (!rect.isEmpty())
                    path.addRoundedRect(rect, radius, radius);
                QRegion next(path.toFillPolygon().toPolygon());
                if (previous == next)
                    return;
                if (!effect)
                    effect =
                        ext_background_effect_manager_v1_get_background_effect(effects, native->surface());
                auto region = wl_compositor_create_region(qGuiApp->nativeInterface<Wayland>()->compositor());
                for (auto r : next)
                    wl_region_add(region, r.x(), r.y(), r.width(), r.height());
                ext_background_effect_surface_v1_set_blur_region(effect, region);
                wl_region_destroy(region);
                previous = next;
                w->update();
            },
            Qt::QueuedConnection);
    }
    ~Surface() { reset(); }
};
