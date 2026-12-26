#import "Scanner.h"
#import <Network/Network.h>
#import <UIKit/UIKit.h>
#import <arpa/inet.h>
#import <ifaddrs.h>
#import <net/if.h>
#include <Python/Python.h>

static NSString *deviceName = @"iPhone";
static NSString *gateway = @"";
static nw_path_monitor_t monitor;

/// Which Wi-Fi or cable network this phone is on. Mobile data (pdp_ip) and VPNs (utun) are left out on purpose.
static PyObject *hostInfo(PyObject *self, PyObject *args) {
    NSMutableArray *networks = [NSMutableArray array];
    struct ifaddrs *all = NULL;
    if (getifaddrs(&all) == 0) {
        for (struct ifaddrs *a = all; a; a = a->ifa_next) {
            if (!a->ifa_addr || !a->ifa_netmask || a->ifa_addr->sa_family != AF_INET) continue;
            if (!(a->ifa_flags & IFF_UP) || strncmp(a->ifa_name, "en", 2) != 0) continue;
            char ip[INET_ADDRSTRLEN];
            inet_ntop(AF_INET, &((struct sockaddr_in *)a->ifa_addr)->sin_addr, ip, sizeof ip);
            int prefix = __builtin_popcount(((struct sockaddr_in *)a->ifa_netmask)->sin_addr.s_addr);
            [networks addObject:@{@"name": @(a->ifa_name), @"ip": @(ip), @"prefix": @(prefix)}];
        }
        freeifaddrs(all);
    }
    NSString *router;
    @synchronized (Scanner.class) { router = gateway; }
    NSData *json = [NSJSONSerialization dataWithJSONObject:@{@"name": deviceName, @"gateway": router, @"networks": networks} options:0 error:nil];
    return PyUnicode_FromStringAndSize(json.bytes, json.length);
}

static PyMethodDef hostMethods[] = {{"info", hostInfo, METH_NOARGS, NULL}, {NULL}};
static struct PyModuleDef hostModule = {PyModuleDef_HEAD_INIT, "_rollcall_host", NULL, -1, hostMethods};
static PyObject *initHost(void) { return PyModule_Create(&hostModule); }

@implementation Scanner

+ (void)watchGateway {
    monitor = nw_path_monitor_create();
    nw_path_monitor_set_queue(monitor, dispatch_get_global_queue(QOS_CLASS_UTILITY, 0));
    nw_path_monitor_set_update_handler(monitor, ^(nw_path_t path) {
        __block NSString *found = @"";
        if (!nw_path_uses_interface_type(path, nw_interface_type_cellular)) {
            nw_path_enumerate_gateways(path, ^bool(nw_endpoint_t endpoint) {
                if (nw_endpoint_get_type(endpoint) != nw_endpoint_type_address) return true;
                const struct sockaddr *address = nw_endpoint_get_address(endpoint);
                if (address->sa_family != AF_INET) return true;
                char ip[INET_ADDRSTRLEN];
                inet_ntop(AF_INET, &((const struct sockaddr_in *)address)->sin_addr, ip, sizeof ip);
                found = @(ip);
                return false;
            });
        }
        @synchronized (Scanner.class) { gateway = found; }
    });
    nw_path_monitor_start(monitor);
}

+ (NSString *)begin {
    deviceName = UIDevice.currentDevice.name;
    [self watchGateway];
    NSString *bundle = NSBundle.mainBundle.resourcePath;
    PyImport_AppendInittab("_rollcall_host", initHost);

    PyPreConfig before;
    PyPreConfig_InitIsolatedConfig(&before);
    before.utf8_mode = 1;
    PyStatus status = Py_PreInitialize(&before);
    if (PyStatus_Exception(status)) return @(status.err_msg ?: "Python could not prepare");

    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    config.buffered_stdio = 0;
    config.write_bytecode = 0;
    config.install_signal_handlers = 1; // also stops a closed connection from ending the app
    status = PyConfig_SetBytesString(&config, &config.home, [bundle stringByAppendingPathComponent:@"python"].fileSystemRepresentation);
    if (!PyStatus_Exception(status)) status = PyConfig_Read(&config);
    if (!PyStatus_Exception(status)) {
        wchar_t *code = Py_DecodeLocale([bundle stringByAppendingPathComponent:@"app"].fileSystemRepresentation, NULL);
        status = PyWideStringList_Append(&config.module_search_paths, code);
        PyMem_RawFree(code);
    }
    if (!PyStatus_Exception(status)) status = Py_InitializeFromConfig(&config);
    NSString *problem = PyStatus_Exception(status) ? @(status.err_msg ?: "Python could not start") : nil;
    PyConfig_Clear(&config);
    if (!problem) PyEval_SaveThread(); // let other threads use Python
    return problem;
}

/// Calls a function in mobile.py that gives back text. Takes ownership of `args`.
static NSString *call(const char *name, PyObject *args) {
    NSString *text = nil;
    PyObject *module = PyImport_ImportModule("mobile");
    PyObject *function = module ? PyObject_GetAttrString(module, name) : NULL;
    PyObject *result = function && args ? PyObject_CallObject(function, args) : NULL;
    if (result) {
        const char *utf8 = PyUnicode_AsUTF8(result);
        if (utf8) text = @(utf8);
    }
    if (PyErr_Occurred()) PyErr_Print();
    Py_XDECREF(result);
    Py_XDECREF(function);
    Py_XDECREF(module);
    Py_XDECREF(args);
    return text;
}

+ (NSString *)startDemo:(BOOL)demo {
    NSString *support = NSSearchPathForDirectoriesInDomains(NSApplicationSupportDirectory, NSUserDomainMask, YES).firstObject;
    NSString *data = [support stringByAppendingPathComponent:@"devices"];
    PyGILState_STATE gil = PyGILState_Ensure();
    NSString *url = nil;
    PyObject *host = PyImport_ImportModule("_rollcall_host");
    PyObject *info = host ? PyObject_GetAttrString(host, "info") : NULL;
    if (info) url = call("start", Py_BuildValue("(sNOO)", data.UTF8String, info, demo ? Py_True : Py_False, Py_False));
    else PyErr_Print();
    Py_XDECREF(host);
    PyGILState_Release(gil);
    return url;
}

+ (NSString *)ensure {
    PyGILState_STATE gil = PyGILState_Ensure();
    NSString *url = call("ensure", PyTuple_New(0));
    PyGILState_Release(gil);
    return url;
}

+ (NSString *)saveCsv {
    NSString *folder = [NSTemporaryDirectory() stringByAppendingPathComponent:@"share"];
    PyGILState_STATE gil = PyGILState_Ensure();
    NSString *path = call("save_csv", Py_BuildValue("(s)", folder.UTF8String));
    PyGILState_Release(gil);
    return path;
}

@end
