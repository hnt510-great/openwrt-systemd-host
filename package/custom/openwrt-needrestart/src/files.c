// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"
#include <sys/sysmacros.h>

static bool elf(int fd)
{
	unsigned char magic[4];

	return pread(fd, magic, sizeof(magic), 0) == sizeof(magic) && !memcmp(magic, "\177ELF", 4);
}

static bool same_object(const struct stat *a, const struct stat *b)
{
	return a->st_dev == b->st_dev && a->st_ino == b->st_ino && a->st_size == b->st_size &&
	       a->st_mtim.tv_sec == b->st_mtim.tv_sec && a->st_mtim.tv_nsec == b->st_mtim.tv_nsec &&
	       a->st_ctim.tv_sec == b->st_ctim.tv_sec && a->st_ctim.tv_nsec == b->st_ctim.tv_nsec;
}

/* 1: verified different bytes, 0: identical, -1: unable to establish. */
static int different(struct scan *ctx, int old, int current)
{
	struct stat a, b, after_a, after_b;
	char x[65536], y[65536];
	int result = 0;

	if (fstat(old, &a) || fstat(current, &b) || !S_ISREG(a.st_mode) || !S_ISREG(b.st_mode) ||
	    !elf(old) || !elf(current))
		return -1;
	if (a.st_size != b.st_size)
		return 1;
	if (same_object(&a, &b))
		return 0;
	for (size_t i = 0; i < ctx->comparison_count; i++)
		if (same_object(&a, &ctx->comparisons[i].old) &&
		    same_object(&b, &ctx->comparisons[i].current))
			return ctx->comparisons[i].result;
	/* Large native executables are common. Stream with fixed buffers and
	 * the existing deadline rather than treating size alone as unverified.
	 */
	for (off_t n = 0; n < a.st_size;) {
		size_t size =
			a.st_size - n < (off_t)sizeof(x) ? (size_t)(a.st_size - n) : sizeof(x);
		if (millis() > ctx->deadline || pread(old, x, size, n) != (ssize_t)size ||
		    pread(current, y, size, n) != (ssize_t)size)
			return -1;
		if (memcmp(x, y, size)) {
			result = 1;
			break;
		}
		n += size;
	}
	if (fstat(old, &after_a) || fstat(current, &after_b) || !same_object(&a, &after_a) ||
	    !same_object(&b, &after_b))
		return -1;
	if (ctx->comparison_count < ARRAY_SIZE(ctx->comparisons)) {
		ctx->comparisons[ctx->comparison_count].old = a;
		ctx->comparisons[ctx->comparison_count].current = b;
		ctx->comparisons[ctx->comparison_count++].result = result;
	}
	return result;
}

bool strip_deleted(char *file)
{
	static const char suffix[] = " (deleted)";
	size_t len = strlen(file), n = sizeof(suffix) - 1;

	if (len <= n || strcmp(file + len - n, suffix))
		return false;
	file[len - n] = 0;
	return true;
}

static void report_probe_error(struct scan *ctx, pid_t pid, int error)
{
	char detail[256];

	snprintf(detail, sizeof(detail), "PID %d: mapped code unavailable (%s)", pid,
		 strerror(error));
	problem(ctx, HOST, "probe", detail);
}

static const char *file_change(struct scan *ctx, int root, pid_t pid, const char *file,
			       const char *object, bool deleted, bool executable, unsigned int maj,
			       unsigned int min, uint64_t ino)
{
	char proc[160];
	struct stat installed, loaded;
	const char *reason = NULL;
	int current, old = -1, comparison;

	/* A bind mount may still point at the previous package's inode. */
	if (deleted && get(ctx->packages, file))
		root = ctx->host_root;
	current = rooted_open(root, file, O_RDONLY | O_NONBLOCK);
	if (current < 0) {
		if (errno != ENOENT) {
			report_probe_error(ctx, pid, errno);
			return NULL;
		}
		if (!deleted)
			return NULL;
	} else {
		if (fstat(current, &installed)) {
			report_probe_error(ctx, pid, errno);
			goto out;
		}
		if (!S_ISREG(installed.st_mode)) {
			if (deleted)
				problem(ctx, HOST, "replacement",
					"Replacement code is not a regular file");
			goto out;
		}
		/* Most mappings still refer to the installed inode. There is no
		 * need to open a privileged map_files link or read either file.
		 */
		if (!deleted && !executable && major(installed.st_dev) == maj &&
		    minor(installed.st_dev) == min && installed.st_ino == ino)
			goto out;
	}
	snprintf(proc, sizeof(proc), "/proc/%d/%s", pid, object);
#ifdef NEEDRESTART_TEST
	if (*test_root && executable) {
		char retained[160];

		snprintf(retained, sizeof(retained), "/proc/%d/test-exe", pid);
		if (!access(path(retained), F_OK))
			snprintf(proc, sizeof(proc), "%s", retained);
	}
#endif
	old = open(path(proc), O_RDONLY | O_CLOEXEC | O_NONBLOCK);
	if (current < 0) {
		if (executable || (old >= 0 && elf(old)))
			reason = "removed";
		else if (old < 0)
			report_probe_error(ctx, pid, errno);
		goto out;
	}
	if (!deleted && executable) {
		if (old < 0 || fstat(old, &loaded)) {
			report_probe_error(ctx, pid, errno);
			goto out;
		}
		if (loaded.st_dev == installed.st_dev && loaded.st_ino == installed.st_ino)
			goto out;
	}

	/* Replacing an ELF with a script also retires the old native code. */
	if (!elf(current)) {
		if (executable || (old >= 0 && elf(old)))
			reason = "replaced";
		goto out;
	}
	comparison = old >= 0 ? different(ctx, old, current) : -1;
	if (comparison > 0 || (deleted && comparison < 0))
		reason = "replaced";
	else if (comparison < 0)
		problem(ctx, HOST, "mapping",
			"Some differing mapped-file identities could not be verified");
out:
	if (old >= 0)
		close(old);
	if (current >= 0)
		close(current);
	return reason;
}

void inspect_file(struct scan *ctx, json_object *files, int root, pid_t pid, const char *mapped,
		  const char *object, bool executable, unsigned int maj, unsigned int min,
		  uint64_t ino)
{
	char file[PATH_MAX];
	bool deleted;
	const char *reason;

	if (*mapped != '/' || !strncmp(mapped, "/memfd:", 7) || !strncmp(mapped, "/dev/", 5))
		return;
	if (strlen(mapped) >= sizeof(file)) {
		problem(ctx, HOST, "path-limit", "Executable path length limit reached");
		return;
	}
	strcpy(file, mapped);
	deleted = strip_deleted(file);
	/* maps escapes newlines. readlink(exe) already returns literal bytes. */
	if (!executable) {
		for (char *p = file; (p = strstr(p, "\\012"));) {
			*p = '\n';
			memmove(p + 1, p + 4, strlen(p + 4) + 1);
			p++;
		}
	}
	for (size_t i = 0; i < length(files); i++)
		if (!strcmp(str(json_object_array_get_idx(files, i), "path"), file))
			return;
	reason = file_change(ctx, root, pid, file, object, deleted, executable, maj, min, ino);
	if (!reason)
		return;
	if (ctx->evidence_bytes + strlen(file) + 2048 > MAX_BYTES / 2) {
		problem(ctx, HOST, "evidence-limit", "Executable detail output limit reached");
		return;
	}
	ctx->evidence_bytes += strlen(file) + 2048;
	json_object *o = json_object_new_object();

	string(o, "path", file);
	string(o, "reason", reason);
	string(o, "type", executable ? "executable" : "loaded-code");
	if (get(ctx->packages, file))
		json_object_object_add(o, "package", json_object_get(get(ctx->packages, file)));
	json_object_array_add(files, o);
}
