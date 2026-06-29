#include <errno.h>
#include <libgen.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

static FILE *log_file = NULL;
static FILE *fallback_log_file = NULL;

static void log_line(const char *fmt, ...) {
    if (!log_file) {
        if (!fallback_log_file) {
            return;
        }
    }
    time_t now = time(NULL);
    struct tm local_time;
    localtime_r(&now, &local_time);
    char stamp[32];
    strftime(stamp, sizeof(stamp), "%Y-%m-%d %H:%M:%S", &local_time);
    FILE *targets[2] = {log_file, fallback_log_file};

    va_list args;
    va_start(args, fmt);
    for (int i = 0; i < 2; i++) {
        if (!targets[i]) {
            continue;
        }
        fprintf(targets[i], "%s ", stamp);
        va_list copy;
        va_copy(copy, args);
        vfprintf(targets[i], fmt, copy);
        va_end(copy);
        fprintf(targets[i], "\n");
        fflush(targets[i]);
    }
    va_end(args);
}

static void parent_dir(char *path) {
    char *dir = dirname(path);
    if (dir != path) {
        memmove(path, dir, strlen(dir) + 1);
    }
}

static int build_project_dir(char *project_dir, size_t size) {
    char exec_path[PATH_MAX];
    uint32_t exec_size = sizeof(exec_path);
    if (_NSGetExecutablePath(exec_path, &exec_size) != 0) {
        return 0;
    }

    char resolved[PATH_MAX];
    if (!realpath(exec_path, resolved)) {
        return 0;
    }

    strncpy(project_dir, resolved, size - 1);
    project_dir[size - 1] = '\0';
    for (int i = 0; i < 4; i++) {
        parent_dir(project_dir);
    }
    return 1;
}

static int has_app_script(const char *project_dir) {
    char script_path[PATH_MAX];
    snprintf(script_path, sizeof(script_path), "%s/src/vocab_app.py", project_dir);
    return access(script_path, R_OK) == 0;
}

static int run_python_tk_check(const char *python_path) {
    if (access(python_path, X_OK) != 0) {
        log_line("skip %s: not executable (%s)", python_path, strerror(errno));
        return 0;
    }

    pid_t pid;
    char *const argv[] = {(char *)python_path, "-c", "import tkinter", NULL};
    int spawn_result = posix_spawn(&pid, python_path, NULL, NULL, argv, environ);
    if (spawn_result != 0) {
        log_line("skip %s: posix_spawn failed (%s)", python_path, strerror(spawn_result));
        return 0;
    }

    int status = 0;
    if (waitpid(pid, &status, 0) < 0) {
        log_line("skip %s: waitpid failed (%s)", python_path, strerror(errno));
        return 0;
    }
    if (WIFEXITED(status) && WEXITSTATUS(status) == 0) {
        return 1;
    }
    log_line("skip %s: tkinter check failed with status %d", python_path, status);
    return 0;
}

static void show_failure_alert(void) {
    const char *osascript = "/usr/bin/osascript";
    if (access(osascript, X_OK) != 0) {
        return;
    }
    pid_t pid;
    char *const argv[] = {
        (char *)osascript,
        "-e",
        "display alert \"单词本启动失败\" message \"没有找到可用的 Python3/Tkinter。请查看项目 logs/app.log。\"",
        NULL,
    };
    if (posix_spawn(&pid, osascript, NULL, NULL, argv, environ) == 0) {
        int status = 0;
        waitpid(pid, &status, 0);
    }
}

int main(int argc, char **argv) {
    char project_dir[PATH_MAX];
    if (!build_project_dir(project_dir, sizeof(project_dir))) {
        strncpy(project_dir, "/Users/liulin/Documents/单词本", sizeof(project_dir) - 1);
        project_dir[sizeof(project_dir) - 1] = '\0';
    }
    if (!has_app_script(project_dir)) {
        strncpy(project_dir, "/Users/liulin/Documents/单词本", sizeof(project_dir) - 1);
        project_dir[sizeof(project_dir) - 1] = '\0';
    }

    char log_dir[PATH_MAX];
    snprintf(log_dir, sizeof(log_dir), "%s/logs", project_dir);
    mkdir(log_dir, 0755);

    char log_path[PATH_MAX];
    snprintf(log_path, sizeof(log_path), "%s/app.log", log_dir);
    log_file = fopen(log_path, "a");
    fallback_log_file = fopen("/tmp/vocab-book-app.log", "a");

    setenv(
        "PATH",
        "/opt/anaconda3/bin:/opt/homebrew/bin:/usr/local/bin:/Library/Frameworks/Python.framework/Versions/Current/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        1);
    setenv("CONDA_PREFIX", "/opt/anaconda3", 0);
    setenv("HOME", "/Users/liulin", 0);
    setenv("LANG", "zh_CN.UTF-8", 0);

    log_line("launcher project_dir=%s", project_dir);

    char venv_python[PATH_MAX];
    snprintf(venv_python, sizeof(venv_python), "%s/.venv/bin/python3", project_dir);

    const char *candidates[] = {
        "/opt/anaconda3/bin/pythonw",
        "/opt/anaconda3/python.app/Contents/MacOS/python",
        venv_python,
        "/opt/homebrew/bin/python3",
        "/usr/local/bin/python3",
        "/Library/Frameworks/Python.framework/Versions/Current/bin/python3",
        "/opt/anaconda3/bin/python3",
        "/Users/liulin/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3",
        "/usr/bin/python3",
        NULL,
    };

    char script_path[PATH_MAX];
    snprintf(script_path, sizeof(script_path), "%s/src/vocab_app.py", project_dir);
    chdir(project_dir);

    for (int i = 0; candidates[i] != NULL; i++) {
        const char *python_path = candidates[i];
        if (!run_python_tk_check(python_path)) {
            continue;
        }

        int launch_argc = argc + 2;
        char **launch_argv = calloc((size_t)launch_argc + 1, sizeof(char *));
        if (!launch_argv) {
            log_line("failed to allocate launch argv");
            break;
        }
        launch_argv[0] = (char *)python_path;
        launch_argv[1] = script_path;
        for (int arg = 1; arg < argc; arg++) {
            launch_argv[arg + 1] = argv[arg];
        }
        launch_argv[launch_argc] = NULL;

        log_line("launching with %s", python_path);
        fflush(log_file);
        execv(python_path, launch_argv);
        log_line("execv failed for %s: %s", python_path, strerror(errno));
        free(launch_argv);
    }

    log_line("no usable python3 with tkinter found");
    if (log_file) {
        fclose(log_file);
    }
    if (fallback_log_file) {
        fclose(fallback_log_file);
    }
    show_failure_alert();
    return 1;
}
