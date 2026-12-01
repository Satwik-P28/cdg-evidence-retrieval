#include <sqlite3ext.h>
SQLITE_EXTENSION_INIT1
static void phrase_count(const Fts5ExtensionApi *api,Fts5Context *ctx,sqlite3_context *out,int n,sqlite3_value **args){
 (void)n; (void)args; int count=0; int rc=api->xInstCount(ctx,&count); if(rc!=SQLITE_OK){sqlite3_result_error_code(out,rc);return;} sqlite3_result_int(out,count);
}
#ifdef _WIN32
__declspec(dllexport)
#endif
int sqlite3_phrasecount_init(sqlite3 *db,char **err,const sqlite3_api_routines *pApi){
 (void)err; SQLITE_EXTENSION_INIT2(pApi); fts5_api *api=0; sqlite3_stmt *stmt=0; int rc=sqlite3_prepare_v2(db,"SELECT fts5(?1)",-1,&stmt,0); if(rc==SQLITE_OK){sqlite3_bind_pointer(stmt,1,&api,"fts5_api_ptr",0);sqlite3_step(stmt);rc=sqlite3_finalize(stmt);} if(rc!=SQLITE_OK)return rc; if(!api)return SQLITE_ERROR; return api->xCreateFunction(api,"phrase_count",0,phrase_count,0);
}
