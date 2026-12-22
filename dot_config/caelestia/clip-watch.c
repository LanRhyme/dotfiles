// Observe regular Wayland selections only. Drop the compositor's initial offer.
#include <wayland-client.h>
#include <unistd.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
#include <poll.h>
#include <signal.h>
#include "control.h"
typedef struct zwlr_data_control_offer_v1 Offer;
typedef struct zwlr_data_control_device_v1 Device;
static struct wl_display *display;
static struct wl_seat *seat;
static struct zwlr_data_control_manager_v1 *manager;
static int ready;
struct mime { const char *text; int skip; };
static void type(void *data,Offer *o,const char *name) {
    struct mime *m=data;
    if(!strcasecmp(name,"text/plain;charset=utf-8")||!strcasecmp(name,"text/plain")||!strcmp(name,"UTF8_STRING")){
        if(!m->text||!strcasecmp(name,"text/plain;charset=utf-8")){
            free((void*)m->text); m->text=strdup(name);
        }
    }
    if(strcasestr(name,"password")||strcasestr(name,"secret")||strcasestr(name,"sensitive")||
       strcasestr(name,"x-kde-passwordManagerHint")||strcasestr(name,"x-kde-cutselection")||
       !strcasecmp(name,"text/uri-list")||!strncasecmp(name,"image/",6)) m->skip=1;
}
static const struct zwlr_data_control_offer_v1_listener types={type};
static void offer(void *data,Device *d,Offer *o) {
    struct mime *m=calloc(1,sizeof(*m)); if(!m)exit(1);
    zwlr_data_control_offer_v1_add_listener(o,&types,m);
}
static void receive(Offer *o,const char *mime) {
    int f[2]; if(pipe(f))return;
    zwlr_data_control_offer_v1_receive(o,mime,f[1]); close(f[1]);
    wl_display_flush(display);
    unsigned char buf[32769]; size_t size=0;
    struct pollfd r={.fd=f[0],.events=POLLIN};
    while(size<sizeof(buf) && poll(&r,1,500)>0){
        ssize_t n=read(f[0],buf+size,sizeof(buf)-size);
        if(n<0)break;
        if(!n){
            if(size>0){
                printf("%zu\n",size);
                fwrite(buf,1,size,stdout); fflush(stdout);
            }
            break;
        }
        size+=n;
    }
    close(f[0]);
}
static void select_clip(void *data,Device *d,Offer *o){
    if(!o)return;
    struct mime *m=zwlr_data_control_offer_v1_get_user_data(o);
    if(ready&&m->text&&!m->skip)receive(o,m->text);
    free((void*)m->text); free(m);
    zwlr_data_control_offer_v1_destroy(o);
}
static void finished(void *data,Device *d){exit(1);}
static const struct zwlr_data_control_device_v1_listener events={offer,select_clip,finished,NULL};
static void global(void *data,struct wl_registry *reg,uint32_t id,const char *name,uint32_t v){
    if(!strcmp(name,"wl_seat")&&!seat)seat=wl_registry_bind(reg,id,&wl_seat_interface,1);
    if(!strcmp(name,"zwlr_data_control_manager_v1"))manager=wl_registry_bind(reg,id,&zwlr_data_control_manager_v1_interface,1);
}
static void gone(void *data,struct wl_registry *reg,uint32_t id){}
static const struct wl_registry_listener registry={global,gone};
int main(void){
    display=wl_display_connect(NULL); if(!display)return 1;
    struct wl_registry *reg=wl_display_get_registry(display);
    wl_registry_add_listener(reg,&registry,NULL);
    if(wl_display_roundtrip(display)<0||!seat||!manager)return 2;
    Device *dev=zwlr_data_control_manager_v1_get_data_device(manager,seat);
    zwlr_data_control_device_v1_add_listener(dev,&events,NULL);
    if(wl_display_roundtrip(display)<0)return 3;
    ready=1;
    while(wl_display_dispatch(display)>=0){}
    return 1;
}
