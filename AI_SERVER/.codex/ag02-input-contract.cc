#include <vector>
#include <cstdint>
#include <cstddef>
struct Old { int returned; int calls=0;
 constexpr int Read(int16_t* p, int n) { ++calls; for(int i=0;i<n && i<returned;++i)p[i]=7;return returned; }
 constexpr bool InputData(std::vector<int16_t>& data) {
    int samples = Read(data.data(), data.size());
    if (samples > 0) {
        return true;
    }
    return false;
}
 };
struct New { int returned; int calls=0;
 constexpr int Read(int16_t* p, int n) { ++calls; for(int i=0;i<n && i<returned;++i)p[i]=7;return returned; }
 constexpr bool InputData(std::vector<int16_t>& data) {
    if (data.empty()) return false;
    const int samples = Read(data.data(), data.size());
    if (samples <= 0 || static_cast<size_t>(samples) > data.size()) {
        data.clear();
        return false;
    }
    data.resize(static_cast<size_t>(samples));
    return true;
}
 };
constexpr bool checks(){
 {Old c{80};std::vector<int16_t> v(160);if(!c.InputData(v)||v.size()!=160||v[80]!=0)return false;}
 {New c{80};std::vector<int16_t> v(160);if(!c.InputData(v)||v.size()!=80||v.back()!=7)return false;}
 {New c{160};std::vector<int16_t> v(160);if(!c.InputData(v)||v.size()!=160)return false;}
 for(int n:{0,-1,161}){New c{n};std::vector<int16_t> v(160);if(c.InputData(v)||!v.empty())return false;}
 {New c{1};std::vector<int16_t> v;if(c.InputData(v)||c.calls)return false;}
 return true;
}
static_assert(checks(),"InputData partial/full/error contract failed");
