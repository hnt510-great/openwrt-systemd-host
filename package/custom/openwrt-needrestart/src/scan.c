// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"
#include <dirent.h>
#include <sys/sysmacros.h>

#define MAX_PROCESSES 32768
#define MAX_FINDINGS 4096

static bool same_inode(const struct stat *a, const struct stat *b)
{
	return a->st_dev == b->st_dev && a->st_ino == b->st_ino;
}

static bool proc_stat(pid_t pid, const char *file, struct stat *st)
{
	char name[96];

	snprintf(name, sizeof(name), "/proc/%d/%s", pid, file);
	return !stat(path(name), st);
}

/* A service may change its root after loading host code. A private mount
 * namespace alone says nothing about the files it uses. For a separate root
 * AND mount namespace, do not traverse that tree. Check for a host executable
 * instead, using the kernel's object identity rather than a command name.
 */
static bool host_executable(struct scan *ctx, pid_t pid, const char *exe)
{
	struct stat loaded, installed;
	const char *object = "exe";
	char file[PATH_MAX];
	bool deleted, matched;
	int fd;

#ifdef NEEDRESTART_TEST
	if (*test_root)
		object = "test-exe";
#endif

	if (*exe != '/' || !proc_stat(pid, object, &loaded))
		return false;
	strcpy(file, exe);
	deleted = strip_deleted(file);
	fd = rooted_open(ctx->host_root, file, O_PATH);
	if (fd < 0)
		return false;
	matched = !fstat(fd, &installed) && S_ISREG(installed.st_mode) &&
		  (same_inode(&loaded, &installed) ||
		   (deleted && get(ctx->packages, file) && loaded.st_dev == installed.st_dev));

	close(fd);
	return matched;
}

/* Require one unambiguous root mount. For PID 1 also reject the candidate
 * device anywhere in the host mount table, including separate /usr mounts.
 */
static dev_t root_device(pid_t pid, dev_t reject)
{
	char *data = proc_read(pid, "mountinfo", MAX_BYTES), *line, *save;
	dev_t root = 0;

	if (!data)
		return 0;
	for (line = strtok_r(data, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		unsigned int maj, min;
		char mountpoint[3];

		if (sscanf(line, "%*u %*u %u:%u %*s %2s", &maj, &min, mountpoint) != 3 ||
		    makedev(maj, min) == reject) {
			root = 0;
			break;
		}
		if (!strcmp(mountpoint, "/")) {
			if (root) {
				root = 0;
				break;
			}
			root = makedev(maj, min);
		}
	}
	free(data);
	return root;
}

/* A shared PID namespace can coexist with an independent root that denies
 * even stat(). Only exclude it if the executable and every file-backed code
 * mapping belong to that foreign filesystem. Never open files inside it.
 */
static bool independent_code(struct scan *ctx, pid_t pid, const char *exe)
{
	struct stat ns;
	char *maps, *line, *save;
	bool matched = false;
	dev_t dev;

	if (*exe != '/' || !ctx->mntns.st_ino || !proc_stat(pid, "ns/mnt", &ns) ||
	    same_inode(&ns, &ctx->mntns) || managed_process(ctx, pid) ||
	    host_executable(ctx, pid, exe))
		return false;
	dev = root_device(pid, 0);
	if (!dev || dev == ctx->root.st_dev || !root_device(1, dev))
		return false;
	maps = proc_read(pid, "maps", MAX_BYTES);
	if (!maps)
		return false;
	for (line = strtok_r(maps, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		unsigned int maj, min;
		unsigned long long ino;
		char perms[5];
		int n = 0;

		if (sscanf(line, "%*s %4s %*s %x:%x %llu %n", perms, &maj, &min, &ino, &n) != 4 ||
		    !n || millis() >= ctx->deadline) {
			matched = false;
			break;
		}
		if (!strchr(perms, 'x') || !ino)
			continue;
		if (makedev(maj, min) != dev) {
			matched = false;
			break;
		}
		if (!strcmp(line + n, exe))
			matched = true;
	}
	free(maps);
	return matched;
}

/* Even in a private PID namespace a managed service may share the host
 * root. Never traverse a foreign tree to establish ownership. Return either
 * a verified root descriptor or -1 for an intentional exclusion.
 */
static int inspection_root(struct scan *ctx, pid_t pid, const char *exe, bool private_pid,
			   bool *incomplete)
{
	struct stat fs, ns;
	char name[64];
	int fd;

	snprintf(name, sizeof(name), "/proc/%d/root", pid);
	fd = open(path(name), O_PATH | O_DIRECTORY | O_CLOEXEC);
	if (fd < 0 || fstat(fd, &fs)) {
		if (fd >= 0)
			close(fd);
		if (private_pid && !host_executable(ctx, pid, exe))
			return -1;
		if (!private_pid && !*incomplete && independent_code(ctx, pid, exe))
			return -1;
		*incomplete = true;
		return ctx->host_root;
	}
	if (same_inode(&fs, &ctx->root))
		return fd;
	close(fd);

	/* /proc paths are relative to the reader. A chroot in the host
	 * mount namespace can still be using pre-chroot host libraries.
	 */
	if (!ctx->mntns.st_ino || !proc_stat(pid, "ns/mnt", &ns)) {
		*incomplete = true;
		return ctx->host_root;
	}
	if (same_inode(&ns, &ctx->mntns) || host_executable(ctx, pid, exe))
		return ctx->host_root;
	return -1;
}

static void scan_maps(struct scan *ctx, json_object *files, int root, pid_t pid, char *maps)
{
	char *save, *line;

	for (line = strtok_r(maps, "\n", &save); line; line = strtok_r(NULL, "\n", &save)) {
		unsigned long long lo, hi, off, ino;
		unsigned int maj, min;
		char perms[5], object[96];
		int n = 0;

		if (sscanf(line, "%llx-%llx %4s %llx %x:%x %llu %n", &lo, &hi, perms, &off, &maj,
			   &min, &ino, &n) != 7 ||
		    !strchr(perms, 'x') || !ino || !n)
			continue;
		if (millis() >= ctx->deadline) {
			problem(ctx, HOST, "timeout", "Scan time limit reached");
			break;
		}
		snprintf(object, sizeof(object), "map_files/%llx-%llx", lo, hi);
		inspect_file(ctx, files, root, pid, line + n, object, false, maj, min, ino);
	}
}

static void scan_process(struct scan *ctx, pid_t pid)
{
	char proc[128], exe[PATH_MAX], *maps;
	struct stat ns, fs;
	uint64_t start = start_time(pid);
	bool incomplete = false, private_pid = false;
	json_object *files = NULL;
	int root = -1;
	ssize_t len;

	if (pid == getpid())
		return;
	if (!start) {
		/* A vanished process is normal. A live unreadable stat is a gap. */
		if (proc_stat(pid, "stat", &fs) || (errno != ENOENT && errno != ESRCH))
			ctx->unreadable++;
		return;
	}

	/* As in Debian needrestart, exclude known foreign PID namespaces before
	 * touching executable files. An unknown namespace is not an exclusion.
	 */
	if (ctx->pidns.st_ino && proc_stat(pid, "ns/pid", &ns)) {
		private_pid = !same_inode(&ctx->pidns, &ns);
		if (private_pid && !managed_process(ctx, pid)) {
			ctx->excluded++;
			return;
		}
	} else {
		incomplete = true;
	}

	snprintf(proc, sizeof(proc), "/proc/%d/exe", pid);
	len = readlink(path(proc), exe, sizeof(exe));
	maps = NULL;
	if (len < 0 && (errno == ENOENT || errno == ESRCH)) {
		/* A missing exe normally means a kernel thread or a zombie.
		 * Do not throw away live file mappings on that basis alone.
		 */
		maps = proc_read(pid, "maps", MAX_BYTES);
		if (!maps || !*maps) {
			if (!maps && start_time(pid) == start)
				ctx->unreadable++;
			free(maps);
			return;
		}
	}
	if (len < 0 || len == (ssize_t)sizeof(exe)) {
		incomplete = true;
		exe[0] = 0;
	} else {
		exe[len] = 0;
	}

	root = inspection_root(ctx, pid, exe, private_pid, &incomplete);
	if (root < 0) {
		free(maps);
		ctx->excluded++;
		return;
	}
	files = json_object_new_array();
	inspect_file(ctx, files, root, pid, exe, "exe", true, 0, 0, 0);
	if (!maps)
		maps = proc_read(pid, "maps", MAX_BYTES);
	if (maps)
		scan_maps(ctx, files, root, pid, maps);
	else
		incomplete = true;
	free(maps);
#ifdef NEEDRESTART_TEST
	if (*test_root) {
		snprintf(proc, sizeof(proc), "/proc/%d/test-pause", pid);
		if (!access(path(proc), F_OK)) {
			char ready[128];

			snprintf(ready, sizeof(ready), "/proc/%d/test-paused", pid);
			int fd = open(path(ready), O_WRONLY | O_CREAT | O_CLOEXEC, 0600);

			if (fd >= 0)
				close(fd);
			while (!access(path(proc), F_OK) && millis() < ctx->deadline)
				usleep(1000);
		}
	}
#endif
	if (start_time(pid) != start || (length(files) && !add_process(ctx, pid, start, files))) {
		ctx->skipped++;
	} else {
		ctx->scanned++;
		if (incomplete)
			ctx->unreadable++;
	}
	if (root != ctx->host_root)
		close(root);
	json_object_put(files);
}

static void scan_processes(struct scan *ctx)
{
	DIR *d = opendir(path("/proc"));
	unsigned int count = 0;

	ctx->host_root = open(path("/"), O_PATH | O_DIRECTORY | O_CLOEXEC);
	if (!d || ctx->host_root < 0 || fstat(ctx->host_root, &ctx->root)) {
		problem(ctx, HOST, "proc-unavailable", "Cannot enumerate host processes");
		goto out;
	}
	if (!proc_stat(1, "ns/pid", &ctx->pidns))
		problem(ctx, HOST, "namespace", "PID 1 namespace identity unavailable");
	proc_stat(1, "ns/mnt", &ctx->mntns);
	for (;;) {
		errno = 0;
		struct dirent *e = readdir(d);

		if (!e) {
			if (errno)
				problem(ctx, HOST, "proc-unavailable",
					"Host process enumeration failed");
			break;
		}
		if (!isdigit((unsigned char)e->d_name[0]) ||
		    strspn(e->d_name, "0123456789") != strlen(e->d_name))
			continue;
		if (++count > MAX_PROCESSES || millis() >= ctx->deadline ||
		    json_object_object_length(ctx->subjects) >= MAX_FINDINGS) {
			problem(ctx, HOST, "scan-limit", "Process inspection limit reached");
			break;
		}
		scan_process(ctx, atoi(e->d_name));
	}
	if (ctx->unreadable)
		problem(ctx, HOST, "inaccessible",
			"Some live processes or executable mappings were inaccessible");
out:
	if (d)
		closedir(d);
	if (ctx->host_root >= 0)
		close(ctx->host_root);
}

json_object *scan(void)
{
	static const struct {
		const char *name;
		enum check check;
	} inputs[] = {
		{"/lib/apk/db/installed", HOST},
		{RUNTIME "/pending", HOST},
		{"/etc/openwrt-kernel/state.json", KERNEL},
		{"/usr/share/openwrt-kernel/selected.json", KERNEL},
		{"/boot/grub/grubenv", KERNEL},
	};
	struct stat before[ARRAY_SIZE(inputs)] = {}, after;
	bool exists[ARRAY_SIZE(inputs)];
	struct scan *ctx = calloc(1, sizeof(*ctx));
	char *boot;

	if (!ctx)
		return NULL;
	ctx->deadline = millis() + 20000;
	report_init(ctx);
	boot = read_file(path("/proc/sys/kernel/random/boot_id"), 128);
	if (boot)
		boot[strcspn(boot, "\n")] = 0;
	string(ctx->report, "boot_id", boot);
	if (!boot || !*boot)
		problem(ctx, HOST, "boot-id", "Boot identity unavailable");
	free(boot);
	for (size_t i = 0; i < ARRAY_SIZE(inputs); i++)
		exists[i] = !stat(path(inputs[i].name), &before[i]);

	ownership_init(ctx);
	scan_processes(ctx);
	kernel_status(ctx);
	service_advice(ctx);
	ownership_free(ctx);

	for (size_t i = 0; i < ARRAY_SIZE(inputs); i++) {
		bool now = !stat(path(inputs[i].name), &after);

		if (now != exists[i] || (now && !same_file(&before[i], &after))) {
			problem(ctx, inputs[i].check, "changed",
				"Package, kernel, or request state changed during inspection; rescan required");
			json_object_object_add(ctx->report, "changed_during_scan",
					       json_object_new_boolean(true));
		}
	}
	report_finish(ctx);
	json_object *result = ctx->report;

	free(ctx);
	return result;
}
