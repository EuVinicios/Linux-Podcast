// Native host. Keep the bundle identity for the Dock, Keychain and media keys.
#define PY_SSIZE_T_CLEAN
#include <Python.h>
#include <sys/stat.h>
#import <AppKit/AppKit.h>
#import <MediaPlayer/MediaPlayer.h>
#import <UserNotifications/UserNotifications.h>
#import <IOKit/pwr_mgt/IOPMLib.h>

static PyObject *commands(PyObject *self, PyObject *callable) {
    Py_INCREF(callable);
    MPRemoteCommandCenter *c = MPRemoteCommandCenter.sharedCommandCenter;
    c.skipBackwardCommand.preferredIntervals = @[@15];
    c.skipForwardCommand.preferredIntervals = @[@30];
    NSDictionary *controls = @{@"toggle":c.togglePlayPauseCommand, @"play":c.playCommand,
        @"pause":c.pauseCommand, @"skip_back":c.skipBackwardCommand,
        @"skip_forward":c.skipForwardCommand, @"play_next":c.nextTrackCommand};
    for (NSString *name in controls) {
        MPRemoteCommand *cmd = controls[name];
        cmd.enabled = YES;
        [cmd addTargetWithHandler:^MPRemoteCommandHandlerStatus(MPRemoteCommandEvent *event) {
            PyGILState_STATE state = PyGILState_Ensure();
            PyObject *result = PyObject_CallFunction(callable, "s", name.UTF8String);
            if (!result) PyErr_Print();
            Py_XDECREF(result);
            PyGILState_Release(state);
            return MPRemoteCommandHandlerStatusSuccess;
        }];
    }
    Py_RETURN_NONE;
}

static PyObject *playing(PyObject *self, PyObject *args) {
    const char *title, *artist;
    double position, duration, rate;
    if (!PyArg_ParseTuple(args, "ssddd", &title, &artist, &position, &duration, &rate)) return NULL;
    MPNowPlayingInfoCenter *center = MPNowPlayingInfoCenter.defaultCenter;
    center.nowPlayingInfo = *title ? @{
        MPMediaItemPropertyTitle:@(title), MPMediaItemPropertyArtist:@(artist),
        MPMediaItemPropertyPlaybackDuration:@(duration),
        MPNowPlayingInfoPropertyElapsedPlaybackTime:@(position),
        MPNowPlayingInfoPropertyPlaybackRate:@(rate)
    } : nil;
    center.playbackState = rate ? MPNowPlayingPlaybackStatePlaying : MPNowPlayingPlaybackStatePaused;
    static IOPMAssertionID assertion = kIOPMNullAssertionID;
    if (rate && !assertion)
        IOPMAssertionCreateWithName(kIOPMAssertionTypePreventUserIdleSystemSleep,
            kIOPMAssertionLevelOn, CFSTR("PodFlow"), &assertion);
    if (!rate && assertion) {
        IOPMAssertionRelease(assertion);
        assertion = kIOPMNullAssertionID;
    }
    Py_RETURN_NONE;
}

static PyObject *notify(PyObject *self, PyObject *args) {
    const char *title, *body;
    if (!PyArg_ParseTuple(args, "ss", &title, &body)) return NULL;
    UNMutableNotificationContent *content = [UNMutableNotificationContent new];
    content.title = @(title);
    content.body = @(body);
    UNUserNotificationCenter *center = UNUserNotificationCenter.currentNotificationCenter;
    [center requestAuthorizationWithOptions:UNAuthorizationOptionAlert
                         completionHandler:^(BOOL allowed, NSError *error) {
        if (allowed) {
            UNNotificationRequest *request = [UNNotificationRequest
                requestWithIdentifier:NSUUID.UUID.UUIDString content:content trigger:nil];
            [center addNotificationRequest:request withCompletionHandler:nil];
        }
    }];
    Py_RETURN_NONE;
}

static PyObject *reduce_motion(PyObject *self, PyObject *args) {
    return PyBool_FromLong(NSWorkspace.sharedWorkspace.accessibilityDisplayShouldReduceMotion);
}

static PyMethodDef methods[] = {
    {"reduce_motion", reduce_motion, METH_NOARGS, NULL},
    {"notify", notify, METH_VARARGS, NULL},
    {"commands", commands, METH_O, NULL},
    {"playing", playing, METH_VARARGS, NULL},
    {NULL}
};
static PyModuleDef module = {PyModuleDef_HEAD_INIT, "_podflow", NULL, -1, methods};
static PyObject *init_host(void) { return PyModule_Create(&module); }

int main(int argc, char **argv) {
    @autoreleasepool {
        umask(0077);
        NSString *resources = NSBundle.mainBundle.resourcePath;
        if (!resources || chdir(resources.fileSystemRepresentation)) return 1;
        NSString *log = [NSHomeDirectory() stringByAppendingString:@"/Library/Logs/PodFlow.log"];
        freopen(log.fileSystemRepresentation, "a", stderr);
        NSString *data = [resources stringByAppendingString:@"/data:" BREW "/share:/usr/share"];
        setenv("XDG_DATA_DIRS", data.fileSystemRepresentation, 1);
        setenv("GI_TYPELIB_PATH", BREW "/lib/girepository-1.0", 1);
        setenv("PATH", BREW "/bin:/usr/bin:/bin:/usr/sbin:/sbin", 1);
        PyImport_AppendInittab("_podflow", init_host);
        PyConfig cfg;
        PyConfig_InitIsolatedConfig(&cfg);
        cfg.write_bytecode = 0;
        PyConfig_SetBytesString(&cfg, &cfg.program_name, PYTHON_BIN);
        PyConfig_SetBytesArgv(&cfg, argc, argv);
        PyStatus status = Py_InitializeFromConfig(&cfg);
        PyConfig_Clear(&cfg);
        if (PyStatus_Exception(status)) Py_ExitStatusException(status);
        int rc = PyRun_SimpleString("import sys, os\nsys.path.insert(0, os.getcwd())\n"
                                    "from host import run\nrun()");
        Py_FinalizeEx();
        return rc != 0;
    }
}
