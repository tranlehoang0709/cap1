#include "main/boards/custom/esp32-s3-n16r8/local_time_policy.h"
#include <cassert>
#include <cstring>
int main() {
 using P=n16r8::TimePolicy; using A=P::Action;
 assert(!P::ValidUtc(0)); assert(!P::ValidUtc(1704067199));
 assert(!P::AllowsWebsocket("wss://example.test/ws",0));
 assert(P::AllowsWebsocket("wss://example.test/ws",1704067200));
 assert(P::AllowsWebsocket("ws://192.168.1.2/ws",0));
 assert(P::ValidUtc(1704067200)); assert(P::ValidUtc(4102444799LL)); assert(!P::ValidUtc(4102444800LL));
 P p; assert(p.Poll(0,false)==A::None); p.OnIp();
 assert(p.Poll(0,false)==A::StartServer); assert(p.server()==0);
 p.OnIp(); assert(p.Poll(100,false)==A::None);
 assert(p.Poll(14999,false)==A::None);
 assert(p.Poll(15000,false)==A::StartServer); assert(p.server()==1);
 assert(p.Poll(30000,false)==A::StartServer); assert(p.server()==2);
 assert(p.Poll(45000,false)==A::Stop); assert(p.Poll(104999,false)==A::None);
 assert(p.Poll(105000,false)==A::StartServer); assert(p.server()==0);
 assert(p.Poll(105001,true)==A::Stop); assert(p.Poll(105002,true)==A::None);
 p.OnDisconnect(); assert(p.Poll(105003,false)==A::None);
 p.OnIp(); assert(p.Poll(105004,true)==A::None);
 assert(p.Poll(105005,false)==A::StartServer);
 p.OnDisconnect(); assert(p.Poll(105006,false)==A::Stop);
 assert(std::strcmp(P::Server(0),"time.windows.com")==0);
 assert(std::strcmp(P::Server(1),"time.google.com")==0);
 assert(std::strcmp(P::Server(2),"time.cloudflare.com")==0);
 return 0;
}
