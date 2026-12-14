/* Delay-load host-resolution hook for the Windows OGR Parquet plugin (pyramids-lazy #99).
 *
 * The plugin is linked with /DELAYLOAD:<core gdal dll>, so its GDAL imports are not bound at load
 * time. The first time a delayed GDAL symbol is called, the MSVC delay-load helper fires this
 * notification hook *before* it would LoadLibrary the recorded DLL name. By returning the HMODULE
 * of the libgdal already resident in the process, every delayed GDAL import is then resolved with
 * GetProcAddress against THAT module -- whatever its file name:
 *
 *   - gdal-<hash>.dll  in a pip platform-wheel pyramids-core (delvewheel's content-hashed name),
 *   - gdal.dll         in a conda/pixi environment (conda-forge's unhashed name),
 *
 * and for any core release, so one binary loads in every layout and can never pull a second
 * libgdal into the process. The recorded /DELAYLOAD name is therefore never actually used to
 * LoadLibrary -- it only has to be a name the linker can record, which keeps build-windows.ps1's
 * existing `LIBRARY <core gdal dll>` import lib harmless. See #97 (macOS counterpart,
 * -undefined dynamic_lookup) and #100 (Linux, blocked on core RTLD_GLOBAL).
 *
 * The resident module is found by EXPORT, not by name: the module that exports GDALAllRegister is
 * libgdal, regardless of what the DLL is called. GDALAllRegister is a stable, always-exported GDAL
 * C entry point.
 */

#include <windows.h>
#include <psapi.h>
#include <delayimp.h>

static FARPROC WINAPI dli_hook(unsigned reason, DelayLoadInfo *info) {
    (void)info;
    if (reason == dliNotePreLoadLibrary) {
        HMODULE modules[1024];
        DWORD needed = 0;
        if (EnumProcessModules(GetCurrentProcess(), modules, sizeof(modules), &needed)) {
            DWORD count = needed / (DWORD)sizeof(HMODULE);
            if (count > 1024) {
                count = 1024;
            }
            for (DWORD i = 0; i < count; i++) {
                if (GetProcAddress(modules[i], "GDALAllRegister")) {
                    /* Bind every delayed import of this DLL to the resident libgdal. */
                    return (FARPROC)modules[i];
                }
            }
        }
    }
    /* Any other notification, or libgdal not found: fall back to the default loader. */
    return NULL;
}

/* The MSVC delay-load runtime calls through this global if it is non-NULL. */
const PfnDliHook __pfnDliNotifyHook2 = dli_hook;
