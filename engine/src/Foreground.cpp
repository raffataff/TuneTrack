// Bringing a plugin window in front of the browser. The engine is a background process: Windows does not let it
// take the foreground by itself, so a window it opens would land behind the page whose button opened it. Kept in
// a file of its own so <windows.h> never meets the JUCE headers.
#include "Foreground.h"

#ifdef _WIN32
 #ifndef NOMINMAX
  #define NOMINMAX
 #endif
 #define WIN32_LEAN_AND_MEAN
 #include <windows.h>
#endif

namespace tt
{
void bringToFront (void* handle)
{
#ifdef _WIN32
    auto* w = static_cast<HWND> (handle);
    if (w == nullptr || ! IsWindow (w))
        return;
    if (IsIconic (w))
        ShowWindow (w, SW_RESTORE);
    // above every ordinary window (the browser included) without staying always-on-top
    SetWindowPos (w, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
    SetWindowPos (w, HWND_NOTOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_SHOWWINDOW);
    // and focused: sharing the input queue of the window in front for a moment lets this thread take it
    const DWORD me = GetCurrentThreadId();
    const HWND front = GetForegroundWindow();
    const DWORD theirs = front != nullptr ? GetWindowThreadProcessId (front, nullptr) : 0;
    const bool attached = theirs != 0 && theirs != me && AttachThreadInput (me, theirs, TRUE);
    BringWindowToTop (w);
    SetForegroundWindow (w);
    SetFocus (w);
    if (attached)
        AttachThreadInput (me, theirs, FALSE);
    if (GetForegroundWindow() != w)
    {
        FLASHWINFO f { sizeof (FLASHWINFO), w, FLASHW_TRAY | FLASHW_TIMERNOFG, 3, 0 };
        FlashWindowEx (&f);  // still refused: at least the taskbar says where it is
    }
#else
    (void) handle;
#endif
}
}  // namespace tt
