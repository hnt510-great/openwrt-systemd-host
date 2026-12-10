#!/bin/sh
# Run as the ordinary desktop user in the candidate Qt/Plasma image.
set -eu

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
cd "$work"

cat > main.cpp <<'SRC'
#include <QApplication>
#include <QFile>
#include <QImage>
#include <QSqlDatabase>
#include <QSqlQuery>
#include <QTimer>
#include "ui_window.h"

class Probe : public QObject
{
    Q_OBJECT
};

int main(int argc, char **argv)
{
    QApplication app(argc, argv);
    QWidget window;
    Ui::Window ui;
    ui.setupUi(&window);
    if (QFile(":/payload.txt").size() != 6 || ui.label->text() != "Qt native probe")
        return 1;
    const auto gif = QByteArray::fromBase64("R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7");
    QImage image(1, 1, QImage::Format_RGB32);
    image.fill(Qt::red);
    if (QImage::fromData(gif, "GIF").size() != QSize(1, 1)
        || !image.save("probe.jpg", "JPEG") || QImage("probe.jpg").size() != QSize(1, 1))
        return 4;

    auto database = QSqlDatabase::addDatabase("QSQLITE");
    database.setDatabaseName(":memory:");
    if (!database.open())
        return 2;
    QSqlQuery query;
    if (!query.exec("CREATE TABLE probe(n INTEGER)") ||
        !query.exec("INSERT INTO probe VALUES (42)") ||
        !query.exec("SELECT n FROM probe") || !query.next() ||
        query.value(0).toInt() != 42)
        return 3;

    Probe probe;
    QTimer timer;
    QObject::connect(&timer, &QTimer::timeout, &probe, [&app] { app.exit(0); });
    timer.start(10);
    return app.exec();
}

#include "main.moc"
SRC
cat > window.ui <<'UI'
<ui version="4.0">
 <class>Window</class>
 <widget class="QWidget" name="Window">
  <widget class="QLabel" name="label"><property name="text"><string>Qt native probe</string></property></widget>
 </widget>
 <resources/>
 <connections/>
</ui>
UI
printf 'probe\n' > payload.txt
printf '%s\n' '<RCC><qresource><file>payload.txt</file></qresource></RCC>' > payload.qrc
cat > qml.cpp <<'SRC'
#include <QFile>
#include <QGuiApplication>
#include <QQmlComponent>
#include <QQmlEngine>
#include <QQuickItem>
#include <QQuickWindow>
#include <QTimer>
#include <memory>

int main(int argc, char **argv)
{
    QGuiApplication app(argc, argv);
    QQmlEngine engine;
    QQmlComponent component(&engine);
    component.loadFromModule("Native.Probe", "Probe");
    std::unique_ptr<QObject> object(component.create());
    auto *item = qobject_cast<QQuickItem *>(object.get());
    if (!item || item->property("answer").toInt() != 42)
        return 1;
    QQuickWindow window;
    window.setTitle("OpenWrt Qt QML probe");
    window.resize(400, 180);
    item->setParentItem(window.contentItem());
    const QString ready = qEnvironmentVariable("M8_QML_READY");
    QTimer keyboard;
    QObject::connect(&window, &QQuickWindow::frameSwapped, &app, [&] {
        if (ready.isEmpty()) {
            app.exit(0);
            return;
        }
        QFile marker(ready);
        if (!marker.open(QIODevice::WriteOnly) || marker.write("ready\n") != 6)
            app.exit(3);
    }, Qt::SingleShotConnection);
    QObject::connect(&keyboard, &QTimer::timeout, &app, [&] {
        if (item->property("answer").toInt() == 43)
            app.exit(0);
    });
    keyboard.start(50);
    QTimer::singleShot(ready.isEmpty() ? 5000 : 30000, &app, [&app] { app.exit(2); });
    window.show();
    item->forceActiveFocus();
    return app.exec();
}
SRC
cat > Probe.qml <<'QML'
import QtQuick

Rectangle {
    property int answer: 42
    anchors.fill: parent
    color: "#17263c"
    Keys.onPressed: event => {
        if (event.key === Qt.Key_M)
            answer = 43
    }
    Text {
        anchors.centerIn: parent
        text: "OpenWrt Qt QML probe " + parent.answer
        color: "white"
    }
}
QML
cat > CMakeLists.txt <<'CMAKE'
cmake_minimum_required(VERSION 3.22)
project(OpenWrtQtProbe LANGUAGES CXX)
find_package(Qt6 REQUIRED COMPONENTS Core Gui Widgets Network DBus Xml Test
    Quick Qml Sql OpenGL OpenGLWidgets Svg Charts Multimedia TextToSpeech WaylandClient
    LinguistTools UiTools)
qt_standard_project_setup(REQUIRES 6.11)
set(CMAKE_AUTORCC ON)
qt_add_executable(widgets main.cpp window.ui payload.qrc)
target_link_libraries(widgets PRIVATE Qt6::Widgets Qt6::Sql)
qt_add_executable(qmlprobe qml.cpp)
qt_add_qml_module(qmlprobe URI Native.Probe VERSION 1.0 QML_FILES Probe.qml)
target_link_libraries(qmlprobe PRIVATE Qt6::Quick)
CMAKE
cmake -S . -B cmake -G Ninja
cmake --build cmake --verbose
QT_QPA_PLATFORM=offscreen timeout 20 ./cmake/widgets
timeout 35 ./cmake/qmlprobe
if [ "${XDG_RUNTIME_DIR:-}" ]; then
    session_environment="$(systemctl --user show-environment)"
    DISPLAY="$(printf '%s\n' "$session_environment" | sed -n 's/^DISPLAY=//p')"
    XAUTHORITY="$(printf '%s\n' "$session_environment" | sed -n 's/^XAUTHORITY=//p')"
    test -n "$DISPLAY"
    if [ -n "$XAUTHORITY" ]; then
        export XAUTHORITY
    fi
    DISPLAY="$DISPLAY" QT_QPA_PLATFORM=xcb timeout 20 ./cmake/widgets
fi

cat > probe.pro <<'QMAKE'
QT += widgets sql
SOURCES += main.cpp
FORMS += window.ui
RESOURCES += payload.qrc
QMAKE
mkdir qmake
(cd qmake && qmake6 ../probe.pro && make && QT_QPA_PLATFORM=minimal timeout 20 ./probe)

moc main.cpp -o main.moc
uic window.ui -o ui_window.h
rcc payload.qrc -o payload.cpp
g++ -std=c++17 $(pkg-config --cflags Qt6Widgets Qt6Sql) \
    main.cpp payload.cpp $(pkg-config --libs Qt6Widgets Qt6Sql) -o pkgconfig-probe
QT_QPA_PLATFORM=offscreen timeout 20 ./pkgconfig-probe
for module in Core Gui Widgets Network DBus Xml Test Quick Qml Sql OpenGL OpenGLWidgets Svg Charts Multimedia TextToSpeech WaylandClient; do
    pkg-config --exists "Qt6$module"
done

cat > probe.ts <<'TS'
<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE TS>
<TS version="2.1" language="zh_CN">
 <context><name>Probe</name><message><source>Settings</source><translation>设置</translation></message></context>
</TS>
TS
lrelease probe.ts -qm probe.qm
test -s probe.qm
printf '%s\n' 'Qt native CMake, QML, qmake, pkg-config, Linguist and SQLite passed'
