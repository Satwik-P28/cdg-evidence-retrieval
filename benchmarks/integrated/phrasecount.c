/*
 * Native exact phrase-instance count for SQLite FTS5.
 *
 * Provenance: copied from experiments/round-300/phrasecount.c at pinned commit
 * 4e2d49657c86eef2c0b38aaef866523b313f82c7.  It returns xInstCount for the
 * current row, so overlapping instances ("a a" in "a a a a a" -> 4) and
 * child-only phrase matches are counted.  This is the R302 control; counting
 * highlight() ranges is known to merge overlapping instances and is never used
 * as an occurrence oracle.
 *
 * Build (Linux, GCC, SQLite headers):
 *   gcc -O2 -fPIC -shared -I"$SQLITE3EXT_INCLUDE" phrasecount.c -o phrasecount.so
 */
#include <sqlite3ext.h>
#include <stdlib.h>
#include <string.h>
SQLITE_EXTENSION_INIT1
static void phrase_count(const Fts5ExtensionApi *api,Fts5Context *ctx,sqlite3_context *out,int n,sqlite3_value **args){
 (void)n; (void)args; int count=0; int rc=api->xInstCount(ctx,&count); if(rc!=SQLITE_OK){sqlite3_result_error_code(out,rc);return;} sqlite3_result_int(out,count);
}
/* Exact occurrence offsets as JSON [[column, token_offset], ...]. */
static void phrase_offsets(const Fts5ExtensionApi *api,Fts5Context *ctx,sqlite3_context *out,int n,sqlite3_value **args){
 (void)n; (void)args; int count=0; int rc=api->xInstCount(ctx,&count); if(rc!=SQLITE_OK){sqlite3_result_error_code(out,rc);return;}
 char *buf=(char*)sqlite3_malloc((sqlite3_int64)count*32+3); if(!buf){sqlite3_result_error_nomem(out);return;}
 char *p=buf; *p++='[';
 for(int i=0;i<count;i++){
  int phrase=0,col=0,off=0; rc=api->xInst(ctx,i,&phrase,&col,&off);
  if(rc!=SQLITE_OK){sqlite3_free(buf);sqlite3_result_error_code(out,rc);return;}
  if(i) *p++=','; *p++='['; sqlite3_snprintf(16,p,"%d",col); p+=strlen(p); *p++=','; sqlite3_snprintf(16,p,"%d",off); p+=strlen(p); *p++=']';
 }
 *p++=']'; *p='\0'; sqlite3_result_text(out,buf,-1,sqlite3_free);
}
#ifdef _WIN32
__declspec(dllexport)
#endif
int sqlite3_phrasecount_init(sqlite3 *db,char **err,const sqlite3_api_routines *pApi){
 (void)err; SQLITE_EXTENSION_INIT2(pApi); fts5_api *api=0; sqlite3_stmt *stmt=0; int rc=sqlite3_prepare_v2(db,"SELECT fts5(?1)",-1,&stmt,0); if(rc==SQLITE_OK){sqlite3_bind_pointer(stmt,1,&api,"fts5_api_ptr",0);sqlite3_step(stmt);rc=sqlite3_finalize(stmt);} if(rc!=SQLITE_OK)return rc; if(!api)return SQLITE_ERROR; rc=api->xCreateFunction(api,"phrase_count",0,phrase_count,0); if(rc!=SQLITE_OK)return rc; return api->xCreateFunction(api,"phrase_offsets",0,phrase_offsets,0);
}
