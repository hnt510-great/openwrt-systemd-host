/* SPDX-License-Identifier: GPL-2.0-only */
#ifndef NEEDRESTART_H
#define NEEDRESTART_H

#define _GNU_SOURCE
#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>
#include <json-c/json.h>

#define RUNTIME "/run/openwrt-needrestart"
#define MAX_BYTES (4 * 1024 * 1024)
#define ARRAY_SIZE(a) (sizeof(a) / sizeof((a)[0]))

#ifdef NEEDRESTART_TEST
extern const char *test_root;
#else
#define test_root ""
#endif

enum check { HOST, KERNEL };

struct scan {
	int64_t deadline;
	json_object *report, *warnings, *subjects, *packages, *procd;
#ifdef NEEDRESTART_TEST
	json_object *owners;
#endif
	unsigned int scanned, skipped, excluded, unreadable;
	struct stat pidns, mntns, root;
	int host_root;
	size_t evidence_bytes;

	/* Reuse streamed comparisons only while both objects retain their metadata. */
	struct {
		struct stat old, current;
		int result;
	} comparisons[512];
	size_t comparison_count;
};

/* util.c */
int64_t millis(void);
json_object *get(json_object *o, const char *key);
size_t length(json_object *o);
const char *str(json_object *o, const char *key);
void string(json_object *o, const char *key, const char *s);
void number(json_object *o, const char *key, int64_t n);
const char *path(const char *name);
char *read_file(const char *p, size_t limit);
json_object *read_json_limit(const char *p, size_t limit);
json_object *read_json(const char *p);
char *command(int64_t deadline, uid_t uid, char *const argv[], int timeout);
char *proc_read(pid_t pid, const char *file, size_t max);
uint64_t start_time(pid_t pid);
char *group(pid_t pid);
int rooted_open(int root, const char *p, int flags);
bool same_file(const struct stat *a, const struct stat *b);

/* report.c */
void report_init(struct scan *ctx);
void problem(struct scan *ctx, enum check check, const char *code, const char *reason);
void report_finish(struct scan *ctx);
void print_text(json_object *report);

/* services.c */
void ownership_init(struct scan *ctx);
void ownership_free(struct scan *ctx);
bool managed_process(struct scan *ctx, pid_t pid);
bool add_process(struct scan *ctx, pid_t pid, uint64_t start, json_object *files);
void service_advice(struct scan *ctx);

/* files.c */
bool strip_deleted(char *file);
void inspect_file(struct scan *ctx, json_object *files, int root, pid_t pid, const char *mapped,
		  const char *object, bool executable, unsigned int maj, unsigned int min,
		  uint64_t ino);

/* kernel.c */
void kernel_status(struct scan *ctx);

/* scan.c */
json_object *scan(void);

#endif
