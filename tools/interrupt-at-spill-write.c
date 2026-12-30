/* Linux test helper: interrupt only the direct child whose output is observed.
 * Usage: trigger DIR PREFIX default|ignore SIGNAL PROGRAM [ARG ...]
 */
#include <dirent.h>
#include <errno.h>
#include <signal.h>
#include <stdbool.h>
#include <stdio.h>
#include <sys/stat.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ptrace.h>
#include <sys/wait.h>
#include <unistd.h>

static void die(const char *what) {
    perror(what);
    exit(70);
}

static bool published(const char *dir, const char *prefix) {
    DIR *d = opendir(dir);
    if (!d) die("open witness directory");
    const size_t width = strlen(prefix);
    bool found = false;
    for (;;) {
        errno = 0;
        struct dirent *entry = readdir(d);
        if (!entry) {
            if (errno) die("read witness directory");
            break;
        }
        if (strncmp(entry->d_name, prefix, width) == 0) {
            found = true;
            break;
        }
    }
    if (closedir(d)) die("close witness directory");
    return found;
}

/* Stop after a write has reached an owned spill, not during the portable
 * create/unlink gap. The descriptor still names a deleted file on Linux. */
static bool spill_written(pid_t child, const char *dir, const char *prefix) {
    char proc[64], link[128], target[4096];
    snprintf(proc, sizeof proc, "/proc/%ld/fd", (long)child);
    DIR *d = opendir(proc);
    if (!d) die("open own child's descriptors");
    bool found = false;
    const size_t len = strlen(dir), width = strlen(prefix);
    for (struct dirent *entry; (entry = readdir(d));) {
        if (entry->d_name[0] == '.') continue;
        if (snprintf(link, sizeof link, "%s/%.40s", proc, entry->d_name) >= (int)sizeof link) continue;
        ssize_t n = readlink(link, target, sizeof target - 1);
        if (n < 0 || (size_t)n <= len) continue;
        target[n] = 0;
        if (strncmp(target, dir, len) || target[len] != '/' || strncmp(target + len + 1, prefix, width)) continue;
        struct stat st;
        if (stat(link, &st)) die("stat own spill descriptor");
        if (st.st_size != 0) { found = true; break; }
    }
    if (closedir(d)) die("close descriptor view");
    return found;
}

int main(int argc, char **argv) {
    if (argc < 6 || (strcmp(argv[3], "default") && strcmp(argv[3], "ignore"))) return 64;
    const int sig = atoi(argv[4]);
    if (sig != SIGINT && sig != SIGHUP && sig != SIGKILL) return 64;
    if (published(argv[1], argv[2])) return 65;
    const pid_t child = fork();
    if (child < 0) die("fork");
    if (!child) {
        sigset_t one;
        if (sigemptyset(&one) || sigaddset(&one, sig) || sigprocmask(SIG_UNBLOCK, &one, NULL)) die("unblock");
        if (sig != SIGKILL && signal(sig, strcmp(argv[3], "ignore") ? SIG_DFL : SIG_IGN) == SIG_ERR) die("disposition");
        if (ptrace(PTRACE_TRACEME, 0, NULL, NULL)) die("trace own child");
        execv(argv[5], argv + 5);
        die("exec");
    }
    int st;
    if (waitpid(child, &st, 0) != child) die("wait for exec");
    if (!WIFSTOPPED(st) || WSTOPSIG(st) != SIGTRAP) return 71;
    if (ptrace(PTRACE_SETOPTIONS, child, NULL, PTRACE_O_TRACESYSGOOD | PTRACE_O_EXITKILL)) die("trace options");
    int forward = 0;
    bool sent = false;
    for (;;) {
        int request = sent ? PTRACE_CONT : PTRACE_SYSCALL;
        if (ptrace(request, child, NULL, (void *)(long)forward) && !(sent && sig == SIGKILL && errno == ESRCH))
            die("advance child");
        if (waitpid(child, &st, 0) != child) die("wait for child");
        if (!WIFSTOPPED(st)) break;
        int stop = WSTOPSIG(st);
        forward = stop == (SIGTRAP | 0x80) ? 0 : stop;
        if (!sent && !forward && spill_written(child, argv[1], argv[2])) {
            if (kill(child, sig)) die("signal own stopped child");
            sent = true;
        }
    }
    fprintf(stderr, "WITNESS sent=%d raw=%d\n", sent, st);
    return sent && (WIFEXITED(st) || WIFSIGNALED(st)) ? 0 : 72;
}
