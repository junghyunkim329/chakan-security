#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

/* Fail event writes, then signal during cleanup after main has set failed=1. */
size_t fwrite(const void *ptr,size_t size,size_t count,FILE *stream)
{
    static unsigned failures;
    char link[64],path[4096];
    snprintf(link,sizeof(link),"/proc/self/fd/%d",fileno(stream));
    ssize_t length=readlink(link,path,sizeof(path)-1);
    if (length>=0) {
        path[length]=0;
        if (strstr(path,"/ids-events.jsonl")) {
            ++failures;
            if (failures==2 && getenv("IDS_TEST_INTERRUPT_AFTER_FAILURE")) raise(SIGTERM);
            errno=ENOSPC;return 0;
        }
    }
    size_t (*original)(const void *,size_t,size_t,FILE *)=dlsym(RTLD_NEXT,"fwrite");
    return original(ptr,size,count,stream);
}
