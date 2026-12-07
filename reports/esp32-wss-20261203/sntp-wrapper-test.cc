#include <cassert>
#include <ctime>
#include <atomic>
struct timeval {long tv_sec;long tv_usec;};
inline void esp_sntp_set_time_sync_notification_cb(void(*)(timeval*)){}
using esp_event_base_t=int; using esp_event_handler_instance_t=int; using BaseType_t=int;
constexpr int IP_EVENT=1,WIFI_EVENT=2,IP_EVENT_STA_GOT_IP=3,WIFI_EVENT_STA_DISCONNECTED=4,ESP_OK=0,pdPASS=1,ESP_SNTP_OPMODE_POLL=0;
using Handler=void(*)(void*,int,int,void*);
inline Handler ip=nullptr,dis=nullptr; inline int registrations=0,unregisters=0,tasks=0,failreg=0,taskresult=1,iterations=0;
inline void(*worker)(void*)=nullptr;
inline int esp_event_handler_instance_register(int base,int,Handler cb,void*,int* h){++registrations;if(registrations==failreg)return -1;*h=registrations;if(base==IP_EVENT)ip=cb;else dis=cb;return 0;}
inline int esp_event_handler_instance_unregister(int,int,int){++unregisters;return 0;}
inline int xTaskCreate(void(*f)(void*),const char*,int,void*,int,void*){++tasks;worker=f;return taskresult;}
inline bool esp_sntp_enabled(){return false;} inline void esp_sntp_stop(){assert(false);} inline void esp_sntp_setoperatingmode(int){} inline void esp_sntp_setservername(int,const char*){} inline void esp_sntp_init(){assert(false);}
inline long long esp_timer_get_time(){return 0;} inline void vTaskDelay(int ms){assert(ms==250);if(++iterations==5)throw 1;}
#define pdMS_TO_TICKS(x) (x)
#define ESP_LOGE(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
#include "main/boards/custom/esp32-s3-n16r8/local_time_sync.h"
int main(int argc,char**argv){int mode=argc>1?argv[1][0]-'0':0;
 if(mode==1)failreg=1;if(mode==2)failreg=2;if(mode==3)taskresult=0;
 n16r8::RegisterLocalTimeSync();
 if(mode==1){assert(tasks==0&&unregisters==0);return 0;}
 if(mode==2){assert(tasks==0&&unregisters==1);return 0;}
 if(mode==3){assert(tasks==1&&unregisters==2);return 0;}
 assert(tasks==1&&registrations==2);n16r8::RegisterLocalTimeSync();assert(tasks==1&&registrations==2);
 ip(nullptr,1,3,nullptr);assert(n16r8::time_network_ready.load());dis(nullptr,2,4,nullptr);assert(!n16r8::time_network_ready.load());ip(nullptr,1,3,nullptr);
 try{worker(nullptr);}catch(int){} assert(iterations==5);return 0;
}
