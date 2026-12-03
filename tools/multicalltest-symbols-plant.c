/* multicalltest-symbols-plant.c: the plant for tools/multicalltest's
 * symbols step, built by tools/multicalltest-selftest with cc on linux.
 *
 * The step refuses a `bore` whose symbol table names the runtime's thread
 * path: pthread_create, pthread_getattr_np, or glibc's scanf. This program
 * calls the two pthread functions itself, so a dynamic build imports both
 * whatever the wolf runtime links, and the step must fail by each name.
 * It is never installed or archived. */
#define _GNU_SOURCE
#include <pthread.h>

static void *run(void *arg) { return arg; }

int main(void) {
    pthread_t t;
    pthread_attr_t attr;
    if (pthread_create(&t, 0, run, 0) != 0) return 1;
    if (pthread_join(t, 0) != 0) return 1;
    if (pthread_getattr_np(pthread_self(), &attr) != 0) return 1;
    pthread_attr_destroy(&attr);
    return 0;
}
