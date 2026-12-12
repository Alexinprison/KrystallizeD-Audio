/* Minimal GUI entry point for the portable Windows folder. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

#define CAPACITY 32768
#define PRODUCT L"KrystallizeD Audio"

static int error_message(const wchar_t *message) {
    MessageBoxW(NULL, message, PRODUCT, MB_ICONERROR | MB_OK);
    return 1;
}

static BOOL is_file(const wchar_t *name) {
    DWORD attrs = GetFileAttributesW(name);
    return attrs != INVALID_FILE_ATTRIBUTES && !(attrs & FILE_ATTRIBUTE_DIRECTORY);
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR arguments, int show) {
    (void)instance;
    (void)previous;
    (void)show;
    static wchar_t folder[CAPACITY], python[CAPACITY], script[CAPACITY], command[CAPACITY];
    DWORD length = GetModuleFileNameW(NULL, folder, CAPACITY);
    if (!length || length >= CAPACITY)
        return error_message(L"无法定位启动器。请将完整的程序文件夹移到较短的路径再试。");
    wchar_t *slash = wcsrchr(folder, L'\\');
    if (!slash)
        return error_message(L"无法确定程序文件夹。");
    slash[1] = L'\0';

    const wchar_t *interpreter = L"runtime\\pythonw.exe";
    const wchar_t *entry = L"app\\launch.py";
    /* Preserve the original, already-quoted tail. In particular an empty
       argument, a Unicode file name or a literal quote must round-trip. */
    const wchar_t *options = L"\" -I -B \"";
    if (2 * wcslen(folder) + wcslen(interpreter) + wcslen(entry) +
        wcslen(options) + wcslen(arguments) + 4 > CAPACITY)
        return error_message(L"路径或参数过长。请缩短文件夹名称或文件名。");
    wcscat(wcscpy(python, folder), interpreter);
    wcscat(wcscpy(script, folder), entry);
    if (!is_file(python) || !is_file(script))
        return error_message(L"找不到 runtime\\pythonw.exe 或 app\\launch.py。\n\n"
                             L"请保持程序文件夹完整，让启动器与 app 和 runtime 文件夹放在一起。");

    wcscpy(command, L"\"");
    wcscat(command, python);
    wcscat(command, options);
    wcscat(command, script);
    wcscat(command, L"\" ");
    wcscat(command, arguments);

    STARTUPINFOW startup = {0};
    startup.cb = sizeof startup;
    PROCESS_INFORMATION child = {0};
    if (!CreateProcessW(python, command, NULL, NULL, FALSE, CREATE_NO_WINDOW, NULL,
                        NULL, &startup, &child)) {
        DWORD code = GetLastError();
        wchar_t detail[512];
        swprintf(detail, 512, L"无法启动内置 Python，Windows 错误 %lu。\n"
                              L"请检查 runtime 文件夹是否完整。", code);
        return error_message(detail);
    }
    CloseHandle(child.hThread);
    DWORD status = 1;
    if (WaitForSingleObject(child.hProcess, INFINITE) == WAIT_OBJECT_0)
        GetExitCodeProcess(child.hProcess, &status);
    CloseHandle(child.hProcess);
    return (int)status;
}
