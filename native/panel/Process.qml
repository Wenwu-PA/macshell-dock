import QtQuick
import Dock.Native 1.0
Job {
    property var stdout: null
    property var stderr: null
    property bool stdinEnabled: false
    onLine: data => { if (stdout && stdout.read) stdout.read(data) }
    onFinished: (out,err) => {
        if(stdout && stdout.streamFinished){stdout.text=out;stdout.streamFinished()}
        if(stderr && stderr.streamFinished){stderr.text=err;stderr.streamFinished()}
    }
}
