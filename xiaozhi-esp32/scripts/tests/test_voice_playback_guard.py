"""Compile/run negotiated voice drain logic without pretending to build ESP-IDF."""
import pathlib
import subprocess
import tempfile
import unittest

ROOT=pathlib.Path(__file__).resolve().parents[2]

class VoicePlaybackTests(unittest.TestCase):
    def test_drain_count_generation_and_failure(self):
        source=r'''
#include "main/protocols/voice_playback_guard.h"
#include <cassert>
int main() {
    using S=VoicePlaybackGuard::State;
    VoicePlaybackGuard g;
    assert(!g.Begin("", "x"));
    assert(g.Begin("turn1", "generation1"));
    assert(!g.Begin("turn2", "generation2"));
    assert(!g.Receive());
    assert(g.Poll(false).state==S::None);
    assert(g.Poll(true).state==S::Ready);
    auto first=g.Receive(); assert(first>=0x80000000);
    auto second=g.Receive(); assert(second==first);
    assert(!g.Stop("wrong", "generation1", 2));
    assert(g.Stop("turn1", "generation1", 2));
    assert(!g.Receive());
    assert(g.Poll(false).state==S::None);
    g.Played(first,true); g.Played(second,true);
    assert(g.Poll(false).state==S::None);
    // Queue drain + write completion alone MUST NOT acknowledge physical output.
    assert(g.Poll(true).state==S::None);
    auto done=g.Poll(true,true); assert(done.state==S::Complete && done.chunks==2);
    assert(g.Poll(true).state==S::None);
    assert(!g.Stop("turn1","generation1",2));
    assert(g.Begin("turn2","generation2"));
    g.Poll(true); auto next=g.Receive(); assert(next!=first);
    g.Played(first,true); // late callback from previous turn cannot count
    assert(g.Stop("turn2","generation2",1));
    assert(g.Poll(true).state==S::Failed);
    assert(g.Begin("turn3","generation3")); g.Poll(true);
    auto bad=g.Receive(); g.Played(bad,false);
    assert(g.Poll(false).state==S::Failed);
    assert(g.Begin("turn4","generation4")); g.Poll(true); g.Receive();
    assert(g.Stop("turn4","generation4",2));
    assert(g.Poll(false).state==S::Failed);
    assert(g.Begin("turn5","generation5")); g.Cancel();
    assert(!g.Receive() && g.Poll(true).state==S::None);
    assert(g.Begin("queued", "queued")); assert(g.Poll(true).state==S::Ready);
    auto queued=g.Receive(); g.Receive();
    assert(g.Stop("queued", "queued",2));
    auto progress=g.Poll(false,false,true);
    assert(progress.state==S::Progress && progress.chunks==2 && progress.played==0);
    assert(g.Poll(false,false,true).state==S::None);
    g.Played(queued,true);
    assert(g.Poll(false,false,true).played==1);
    g.Played(queued,true);
    progress=g.Poll(true,false,true);
    assert(progress.state==S::Progress && progress.played==2); // Not physical proof.
    assert(g.Poll(true,true,true).state==S::Complete);
    // Consecutive long turns and cancellation retire old callbacks.
    for (int turn=0;turn<120;++turn) {
        assert(g.Begin("long", "long")); assert(g.Poll(true).state==S::Ready);
        auto id=g.Receive();
        for (int i=1;i<600;++i) assert(g.Receive()==id);
        assert(g.Stop("long","long",600));
        for (int i=0;i<600;++i) g.Played(id,true);
        assert(g.Poll(true,false,true).state==S::Progress);
        assert(g.Poll(true,true,true).state==S::Complete);
        assert(g.Begin("abort","abort")); g.Poll(true); auto old=g.Receive(); g.Cancel();
        g.Played(old,true); assert(g.Poll(true,true,true).state==S::None);
    }
    VoicePlaybackGuard other;
    assert(other.Begin("other", "other")); assert(other.Poll(true).state==S::Ready);
}
'''
        with tempfile.TemporaryDirectory() as directory:
            path=pathlib.Path(directory)
            (path/'test.cc').write_text(source)
            subprocess.run(['clang++','-std=c++17','-Wall','-Wextra','-Werror','-pthread','-I',str(ROOT),str(path/'test.cc'),'-o',str(path/'test')],check=True)
            subprocess.run([str(path/'test')],check=True,timeout=5)
