from app.services.robot_transport import AudioPacer

def simulate(lead, count=50):
    clock=0.0
    pace=AudioPacer(lead)
    pace.start(clock)
    sent=[]
    for _ in range(count):
        clock+=max(0,pace.next_at-clock)
        clock+=.01  # transport/scheduling overhead per packet
        sent.append(clock)
        pace.sent(clock)
    return sent

def test_n16r8_transport_overhead_does_not_accumulate_into_audio_starvation():
    sent=simulate(4)
    assert sent[-1]-sent[0] <= 49*.06

def test_no_unbounded_catchup_burst_after_a_stall():
    p=AudioPacer(4);p.start(0);p.sent(10)
    clock=10;burst=0
    while p.next_at <= clock:
        burst+=1;p.sent(clock)
    assert burst <= 5

def test_other_boards_keep_existing_no_lead_default():
    assert simulate(0)[-1] > simulate(4)[-1]
