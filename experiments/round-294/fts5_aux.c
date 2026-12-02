/* R294: FTS5 auxiliary functions for exact phrase-instance counting.
 *
 * Registered through the official FTS5 Extension API (`fts5_api.xCreateFunction`,
 * obtained with the documented `SELECT fts5(?1)` pointer binding).  Three
 * independent instance enumerations are exposed so agreement between them is
 * measured rather than assumed:
 *
 *   cdg_xinstcount(tbl)  -> api->xInstCount
 *   cdg_xinst(tbl)       -> count by iterating api->xInst
 *   cdg_xphrasenext(tbl) -> count by iterating api->xPhraseFirst/xPhraseNext
 *   cdg_offsets(tbl)     -> big-endian int32 offsets of every instance
 *
 * Aux callbacks are `(api, fts_context, sqlite_context, argc, argv)`; the table
 * argument is implicit, so a correct call has argc == 0.  All functions require
 * a single unweighted phrase over a single column: the caller queries
 * `WHERE docs MATCH '<one phrase>'`, so any other shape is an error rather than
 * a silently wrong number.  `detail=full` is required for positions; with
 * `detail=none`/`column` there are no instances, and these functions fail closed
 * instead of returning zero.
 */
#include <sqlite3ext.h>
SQLITE_EXTENSION_INIT1

/* 1 = usable, 0 = caller already reported an error */
static int shape_ok(const Fts5ExtensionApi *api, Fts5Context *fts,
                    sqlite3_context *ctx, int argc) {
    if (argc != 0) {
        sqlite3_result_error(ctx, "aux function takes no arguments", -1);
        return 0;
    }
    if (api->xPhraseCount(fts) != 1) {
        sqlite3_result_error(ctx, "expected exactly one phrase", -1);
        return 0;
    }
    if (api->xColumnCount(fts) != 1) {
        sqlite3_result_error(ctx, "expected exactly one column", -1);
        return 0;
    }
    return 1;
}

static void xinstcount(const Fts5ExtensionApi *api, Fts5Context *fts,
                       sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    int n = 0, rc;
    (void)argv;
    if (!shape_ok(api, fts, ctx, argc)) return;
    rc = api->xInstCount(fts, &n);
    if (rc != SQLITE_OK) { sqlite3_result_error_code(ctx, rc); return; }
    if (n < 1) {
        sqlite3_result_error(ctx, "no phrase instances (detail must be full)", -1);
        return;
    }
    sqlite3_result_int(ctx, n);
}

static void xinst_loop(const Fts5ExtensionApi *api, Fts5Context *fts,
                       sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    int n = 0, rc, i, phrase, col, off, count = 0;
    (void)argv;
    if (!shape_ok(api, fts, ctx, argc)) return;
    rc = api->xInstCount(fts, &n);
    if (rc != SQLITE_OK) { sqlite3_result_error_code(ctx, rc); return; }
    for (i = 0; i < n; ++i) {
        rc = api->xInst(fts, i, &phrase, &col, &off);
        if (rc != SQLITE_OK) { sqlite3_result_error_code(ctx, rc); return; }
        if (phrase != 0 || col != 0 || off < 0) {
            sqlite3_result_error(ctx, "unexpected instance coordinates", -1);
            return;
        }
        ++count;
    }
    sqlite3_result_int(ctx, count);
}

static void xphrasenext_loop(const Fts5ExtensionApi *api, Fts5Context *fts,
                             sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    Fts5PhraseIter iter;
    int rc, col, off, count = 0;
    (void)argv;
    if (!shape_ok(api, fts, ctx, argc)) return;
    rc = api->xPhraseFirst(fts, 0, &iter, &col, &off);
    if (rc != SQLITE_OK) { sqlite3_result_error_code(ctx, rc); return; }
    if (off < 0) {
        sqlite3_result_error(ctx, "no phrase instances (detail must be full)", -1);
        return;
    }
    while (off >= 0) {
        if (col != 0) { sqlite3_result_error(ctx, "unexpected column", -1); return; }
        ++count;
        api->xPhraseNext(fts, &iter, &col, &off);
    }
    sqlite3_result_int(ctx, count);
}

static void offsets_blob(const Fts5ExtensionApi *api, Fts5Context *fts,
                         sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    unsigned char *out;
    int n = 0, rc, i, phrase, col, off, k = 0;
    (void)argv;
    if (!shape_ok(api, fts, ctx, argc)) return;
    rc = api->xInstCount(fts, &n);
    if (rc != SQLITE_OK) { sqlite3_result_error_code(ctx, rc); return; }
    if (n < 1) {
        sqlite3_result_error(ctx, "no phrase instances (detail must be full)", -1);
        return;
    }
    out = (unsigned char *)sqlite3_malloc64((sqlite3_uint64)n * 4);
    if (!out) { sqlite3_result_error_nomem(ctx); return; }
    for (i = 0; i < n; ++i) {
        rc = api->xInst(fts, i, &phrase, &col, &off);
        if (rc != SQLITE_OK || phrase != 0 || col != 0 || off < 0) {
            sqlite3_free(out);
            sqlite3_result_error(ctx, "unexpected instance coordinates", -1);
            return;
        }
        out[k++] = (unsigned char)((off >> 24) & 0xFF);
        out[k++] = (unsigned char)((off >> 16) & 0xFF);
        out[k++] = (unsigned char)((off >> 8) & 0xFF);
        out[k++] = (unsigned char)(off & 0xFF);
    }
    sqlite3_result_blob(ctx, out, n * 4, sqlite3_free);
}

static void row_length(const Fts5ExtensionApi *api, Fts5Context *fts,
                       sqlite3_context *ctx, int argc, sqlite3_value **argv) {
    int n = 0, rc;
    (void)argv;
    if (argc != 0) { sqlite3_result_error(ctx, "takes no arguments", -1); return; }
    rc = api->xColumnSize(fts, -1, &n);
    if (rc != SQLITE_OK) { sqlite3_result_error_code(ctx, rc); return; }
    sqlite3_result_int(ctx, n);
}

#ifdef _WIN32
__declspec(dllexport)
#endif
int sqlite3_cdgaux_init(sqlite3 *db, char **err, const sqlite3_api_routines *api) {
    sqlite3_stmt *st = 0;
    fts5_api *fts = 0;
    int rc;
    SQLITE_EXTENSION_INIT2(api);
    rc = sqlite3_prepare_v2(db, "SELECT fts5(?1)", -1, &st, 0);
    if (rc == SQLITE_OK) rc = sqlite3_bind_pointer(st, 1, &fts, "fts5_api_ptr", 0);
    if (rc == SQLITE_OK) { int step = sqlite3_step(st); if (step != SQLITE_ROW) rc = step; }
    sqlite3_finalize(st);
    if (rc != SQLITE_OK || !fts) {
        *err = sqlite3_mprintf("FTS5 public API unavailable");
        return SQLITE_ERROR;
    }
    rc = fts->xCreateFunction(fts, "cdg_xinstcount", 0, xinstcount, 0);
    if (rc != SQLITE_OK) return rc;
    rc = fts->xCreateFunction(fts, "cdg_xinst", 0, xinst_loop, 0);
    if (rc != SQLITE_OK) return rc;
    rc = fts->xCreateFunction(fts, "cdg_xphrasenext", 0, xphrasenext_loop, 0);
    if (rc != SQLITE_OK) return rc;
    rc = fts->xCreateFunction(fts, "cdg_offsets", 0, offsets_blob, 0);
    if (rc != SQLITE_OK) return rc;
    return fts->xCreateFunction(fts, "cdg_row_length", 0, row_length, 0);
}
