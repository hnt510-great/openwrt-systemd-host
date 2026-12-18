// SPDX-License-Identifier: GPL-2.0-only
#include "needrestart.h"

#define MAX_WARNINGS 128

static const char *const checks[] = {[HOST] = "host", [KERNEL] = "kernel"};

void report_init(struct scan *ctx)
{
	json_object *sections = json_object_new_object();

	ctx->report = json_object_new_object();
	ctx->warnings = json_object_new_array();
	number(ctx->report, "schema_version", 1);
	string(ctx->report, "scope", "host");
	number(ctx->report, "timestamp", time(NULL));
	json_object_object_add(ctx->report, "warnings", ctx->warnings);
	json_object_object_add(ctx->report, "services", json_object_new_array());
	json_object_object_add(ctx->report, "checks", sections);
	for (size_t i = 0; i < ARRAY_SIZE(checks); i++)
		json_object_object_add(sections, checks[i], json_object_new_object());
}

/* Stable issue codes let callers distinguish an ownership gap from a kernel
 * activation problem without parsing human-readable diagnostics.
 */
void problem(struct scan *ctx, enum check check, const char *code, const char *reason)
{
	json_object *section = get(get(ctx->report, "checks"), checks[check]);

	json_object_object_add(section, code, json_object_new_boolean(true));
	for (size_t i = 0; i < length(ctx->warnings); i++)
		if (!strcmp(json_object_get_string(json_object_array_get_idx(ctx->warnings, i)),
			    reason))
			return;
	if (length(ctx->warnings) < MAX_WARNINGS)
		json_object_array_add(ctx->warnings, json_object_new_string(reason));
	else
		json_object_object_add(ctx->report, "warnings_truncated",
				       json_object_new_boolean(true));
}

void report_finish(struct scan *ctx)
{
	json_object *sections = get(ctx->report, "checks");
	bool complete = true;

	for (size_t i = 0; i < ARRAY_SIZE(checks); i++) {
		json_object *section = get(sections, checks[i]);
		bool ok = !json_object_object_length(section);

		complete &= ok;
		string(section, "status", ok ? "complete" : "partial");
	}
	number(ctx->report, "processes_scanned", ctx->scanned);
	number(ctx->report, "processes_exited", ctx->skipped);
	number(ctx->report, "processes_excluded", ctx->excluded);
	number(ctx->report, "processes_unreadable", ctx->unreadable);
	string(ctx->report, "scan_status", complete ? "complete" : "partial");
	json_object_object_add(ctx->report, "complete", json_object_new_boolean(complete));
}

void print_text(json_object *r)
{
	printf("Host restart advice: %s (scanned %lld processes, excluded %lld)\n",
	       str(r, "scan_status"), (long long)json_object_get_int64(get(r, "processes_scanned")),
	       (long long)json_object_get_int64(get(r, "processes_excluded")));
	if (!strcmp(str(r, "scan_status"), "stale")) {
		puts("This report is from a previous boot. Run needrestart again.");
		return;
	}
	json_object *list = get(r, "services");

	if (!length(list))
		puts("No affected host services or processes detected within assessed coverage.");
	for (size_t i = 0; i < length(list); i++) {
		json_object *s = json_object_array_get_idx(list, i),
			    *processes = get(s, "processes");
		printf("\n%s %s%s\n  %s\n", str(s, "kind"), str(s, "name"),
		       json_object_get_boolean(get(s, "disruptive")) ? " [disruptive/maintenance]"
								     : "",
		       str(s, "recommended_action"));
		for (size_t j = 0; j < length(processes); j++) {
			json_object *p = json_object_array_get_idx(processes, j),
				    *files = get(p, "files");
			for (size_t k = 0; k < length(files); k++) {
				json_object *f = json_object_array_get_idx(files, k);

				printf("  PID %lld: %s %s\n",
				       (long long)json_object_get_int64(get(p, "pid")),
				       str(f, "reason"),
				       json_object_to_json_string(get(f, "path")));
			}
		}
	}
	json_object *kernel = get(r, "kernel");

	printf("\nKernel: %s\n", str(kernel, "status"));
	if (*str(kernel, "recommended_action"))
		printf("  %s\n", str(kernel, "recommended_action"));
	list = get(r, "warnings");
	for (size_t i = 0; i < length(list); i++)
		printf("Warning: %s\n", json_object_get_string(json_object_array_get_idx(list, i)));
}
