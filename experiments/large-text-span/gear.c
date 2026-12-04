/* Development comparison: Gear hash boundaries with optional normalization.
 * Inspired by FastCDC (Xia et al., USENIX ATC 2016), not its exact implementation.
 * Output one little-independent decimal chunk size per line.
 */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint64_t mix(uint64_t z) {
 z += UINT64_C(0x9e3779b97f4a7c15);
 z=(z^(z>>30))*UINT64_C(0xbf58476d1ce4e5b9);
 z=(z^(z>>27))*UINT64_C(0x94d049bb133111eb);
 return z^(z>>31);
}
int main(int argc,char **argv) {
 if(argc!=4)return 2;
 char *end=NULL; unsigned long target=strtoul(argv[2],&end,10);
 if(*end||target<1024||target>65536||(target&(target-1)))return 2;
 int normalized=!strcmp(argv[3],"normalized");
 if(!normalized&&strcmp(argv[3],"gear"))return 2;
 FILE *f=fopen(argv[1],"rb"); if(!f)return 1;
 uint64_t table[256];for(unsigned i=0;i<256;i++)table[i]=mix(i);
 unsigned char buf[65536];size_t n, len=0;uint64_t h=0;
 while((n=fread(buf,1,sizeof(buf),f))) {
  for(size_t i=0;i<n;i++){
   ++len;
   if(len<target/4)continue;
   h=(h<<1)+table[buf[i]];
   uint64_t mask=normalized?(len<target?2*target-1:target/2-1):target-1;
   if(len>=target*4||!(h&mask)){printf("%zu\n",len);len=0;h=0;}
  }
 }
 if(ferror(f)){fclose(f);return 1;}
 if(len)printf("%zu\n",len);
 if(fclose(f)||fflush(stdout))return 1;
 return 0;
}
