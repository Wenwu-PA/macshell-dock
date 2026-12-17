static int exercise(Host &host) {
    auto wait = [](int ms) {
        QEventLoop loop;
        QTimer::singleShot(ms, &loop, &QEventLoop::quit);
        loop.exec();
    };
    wait(2100);
    QQuickWindow *panel = nullptr;
    QQuickItem *ui = nullptr;
    for (auto window : qGuiApp->allWindows())
        if (auto w = qobject_cast<QQuickWindow *>(window); w && w->isExposed()) {
            for (auto item : w->contentItem()->childItems())
                if (item->objectName() == "dockUI") {
                    panel = w;
                    ui = item;
                    break;
                }
        }
    if (!panel || !ui)
        return 11;
    auto mouse = [&](QEvent::Type type, QPointF pt, Qt::MouseButton button, Qt::MouseButtons buttons) {
        QMouseEvent e(type, pt, pt, panel->mapToGlobal(pt), button, buttons, Qt::NoModifier);
        QCoreApplication::sendEvent(panel, &e);
    };
    auto center = [&](int i) {
        QVariant value;
        QMetaObject::invokeMethod(ui, "naturalCenter", Q_RETURN_ARG(QVariant, value),
                                  Q_ARG(QVariant, QVariant(i)));
        return QPointF(value.toDouble(), panel->height() - 40);
    };
    auto move = [&](QPointF p, Qt::MouseButtons b = Qt::NoButton) {
        mouse(QEvent::MouseMove, p, Qt::NoButton, b);
    };
    auto click = [&](QPointF p, Qt::MouseButton b) {
        mouse(QEvent::MouseButtonPress, p, b, b);
        mouse(QEvent::MouseButtonRelease, p, b, Qt::NoButton);
    };
    move(center(0));
    wait(500);
    if (ui->property("strength").toReal() < 0.95)
        return 12;
    click(center(0), Qt::RightButton);
    wait(250);
    if (!ui->property("menuOpen").toBool())
        return 13;
    click({30, 30}, Qt::LeftButton);
    wait(300);
    if (ui->property("menuOpen").toBool())
        return 14;
    move(center(0));
    wait(350);
    auto start = center(0);
    mouse(QEvent::MouseButtonPress, start, Qt::LeftButton, Qt::LeftButton);
    move(start + QPointF(15, 0), Qt::LeftButton);
    wait(50);
    move(center(1) + QPointF(28, 0), Qt::LeftButton);
    wait(100);
    if (!ui->property("dragging").toBool())
        return 15;
    mouse(QEvent::MouseButtonRelease, center(1), Qt::LeftButton, Qt::NoButton);
    wait(500);
    if (ui->property("dragging").toBool())
        return 16;
    qInfo() << "Hover, menu, drag OK";
    QQuickWindow target;
    target.setTitle("MacDock test " + QString::number(qApp->applicationPid()));
    target.resize(240, 150);
    target.setColor(QColor("#35a476"));
    target.show();
    wait(750);
    Client *client = nullptr;
    for (auto v : host.values)
        if (auto c = v.value<Client *>(); c->title == target.title()) {
            client = c;
            break;
        }
    if (!client)
        return 17;
    ScreencopyView view;
    view.setSource(client);
    wait(850);
    if (!view.hasContent())
        return 18;
    view.setLive(true);
    wait(240);
    view.setLive(false);
    wait(150);
    if (!view.hasContent())
        return 19;
    client->activate();
    wait(180);
    client->close();
    wait(500);
    if (target.isVisible())
        return 20;
    qInfo() << "Synthetic window preview, activation and close OK";
    return 0;
}
