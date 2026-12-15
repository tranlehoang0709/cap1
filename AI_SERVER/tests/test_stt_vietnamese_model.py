"""The reviewed Vietnamese STT model: decoding options and numbers written back as digits."""
from types import SimpleNamespace

import pytest

from app.clients.local.stt import LocalSTTAdapter, restore_session_word, spoken_numbers_to_digits
from app.core.local_stt_config import LocalSTTSettings


@pytest.mark.parametrize('heard,expected', [
    ('lập kế hoạch tập đàn từ ngày mười tháng một năm hai nghìn hai mươi bảy đến ngày hai mươi lăm tháng một năm hai nghìn hai mươi bảy',
     'lập kế hoạch tập đàn từ ngày 10 tháng 1 năm 2027 đến ngày 25 tháng 1 năm 2027'),
    ('tổng cộng bốn buổi mỗi buổi sáu mươi phút vào buổi tối.', 'tổng cộng 4 buổi mỗi buổi 60 phút vào buổi tối.'),
    ('từ mười chín giờ đến hai mươi giờ.', 'từ 19 giờ đến 20 giờ.'),
    ('ngày mười bốn tháng mười năm hai nghìn hai mươi bảy', 'ngày 14 tháng 10 năm 2027'),
    ('tôi thường đi ngủ lúc hai mươi ba giờ.', 'tôi thường đi ngủ lúc 23 giờ.'),
    ('trước mười phút', 'trước 10 phút'),
    ('lúc bảy giờ ba mươi', 'lúc 7 giờ 30'),
    ('lúc năm giờ sáng', 'lúc 5 giờ sáng'),
    ('ngày hai mươi tháng năm năm hai nghìn hai mươi bảy', 'ngày 20 tháng 5 năm 2027'),
    ('ngày mùng năm tháng tư', 'ngày mùng 5 tháng 4'),
    ('năm hai không hai bảy', 'năm 2027'),
    ('năm hai ngàn không trăm hai mươi bảy', 'năm 2027'),
    ('hai lăm phút', '25 phút'),
    ('một tiếng', '1 tiếng'),
    # Heard on the board: "hai tám" is the everyday way to say the 28th.
    ('dời hạn đến ngày hai tám tháng hai năm hai nghìn hai mươi bảy', 'dời hạn đến ngày 28 tháng 2 năm 2027'),
    ('ngày ba một tháng một', 'ngày 31 tháng 1'),
])
def test_spoken_numbers_become_digits(heard, expected):
    assert spoken_numbers_to_digits(heard) == expected


@pytest.mark.parametrize('text', [
    'không, tôi không đồng ý', 'ba tôi thích trà', 'chờ một chút', 'tôi có hai con mèo',
    'sáng thứ hai tuần sau', 'bốn buổi một tuần'.replace('bốn buổi ', 'buổi '), 'năm sau đi du lịch',
    'đổi tên thành học tư',
])
def test_words_that_are_not_quantities_stay_words(text):
    assert spoken_numbers_to_digits(text) == text


def test_a_weekly_rate_keeps_its_wording():
    assert spoken_numbers_to_digits('bốn buổi một tuần') == '4 buổi một tuần'


def reviewed_model(tmp_path, name='PhoWhisper-small-ct2'):
    folder = tmp_path / name
    folder.mkdir()
    (folder / 'model.bin').write_bytes(b'x')
    return str(folder)


def test_only_the_reviewed_models_are_accepted(tmp_path):
    assert LocalSTTSettings(_env_file=None, model=reviewed_model(tmp_path)).vietnamese_checkpoint
    assert not LocalSTTSettings(_env_file=None).vietnamese_checkpoint
    for other in (reviewed_model(tmp_path, 'some-other-model'), 'vinai/PhoWhisper-large',
                  str(tmp_path / 'missing' / 'PhoWhisper-small-ct2')):
        with pytest.raises(ValueError):
            LocalSTTSettings(_env_file=None, model=other)


def heard_by(settings, words):
    seen = {}

    def transcribe(samples, **options):
        seen.update(options)
        return [SimpleNamespace(text=words)], None

    adapter = LocalSTTAdapter(settings, model_factory=lambda *a, **k: SimpleNamespace(transcribe=transcribe))
    return adapter._transcribe_sync(b'\x00\x00' * 160), seen


def test_the_vietnamese_model_is_decoded_without_timestamps_and_writes_digits(tmp_path):
    settings = LocalSTTSettings(_env_file=None, model=reviewed_model(tmp_path))
    text, options = heard_by(settings, 'lập kế hoạch bốn búi mỗi búi sáu mươi phút.')
    assert text == 'Lập kế hoạch 4 buổi mỗi buổi 60 phút.'
    assert options['without_timestamps'] is True and 'word_timestamps' not in options


def test_the_default_model_is_decoded_as_before():
    text, options = heard_by(LocalSTTSettings(_env_file=None), 'Tổng cộng bốn điểm.')
    assert text == 'Tổng cộng bốn điểm.'
    assert options['word_timestamps'] is True and 'without_timestamps' not in options


@pytest.mark.parametrize('heard,expected', [
    ('Só lịch họp phụ huynh ngày 9 tháng 1 năm 2027.', 'Xóa lịch họp phụ huynh ngày 9 tháng 1 năm 2027.'),
    ('Só lệch họp phụ huynh.', 'Xóa lịch họp phụ huynh.'),
    ('Xóa lịch họp phụ huynh ngày chiến tháng 1 năm 2027.', 'Xóa lịch họp phụ huynh ngày 9 tháng 1 năm 2027.'),
    ('Số mẫu.', 'Số 1.'), ('Số mực.', 'Số 1.'),
    ('Số mẫu giày của tôi là 40.', 'Số mẫu giày của tôi là 40.'),
    ('Kỷ niệm ngày chiến thắng.', 'Kỷ niệm ngày chiến thắng.'),
])
def test_misheard_calendar_words_are_written_back(heard, expected):
    assert restore_session_word(heard) == expected


def test_a_year_said_without_muoi_is_one_number():
    assert spoken_numbers_to_digits('ngày chín tháng một năm hai nghìn hai bảy') == 'ngày 9 tháng 1 năm 2027'


@pytest.mark.parametrize('heard,expected', [
    ('Xóa lịch ngày 8 tháng 1 năm 2002 bảy.', 'Xóa lịch ngày 8 tháng 1 năm 2027.'),
    ('Tạo lịch đi bơi ngày 8 tháng 1 năm 2002 tám từ 7 giờ.', 'Tạo lịch đi bơi ngày 8 tháng 1 năm 2028 từ 7 giờ.'),
    ('Xóa lịch hoặc phụ huynh ngày 8 tháng 1.', 'Xóa lịch họp phụ huynh ngày 8 tháng 1.'),
    ('Đổi lịch hộp phụ huynh.', 'Đổi lịch họp phụ huynh.'),
    ('Gọi cho cô giáo hoặc phụ huynh.', 'Gọi cho cô giáo hoặc phụ huynh.'),
    ('Năm 2002 tôi 7 tuổi.', 'Năm 2002 tôi 7 tuổi.'),
])
def test_year_and_meeting_name_heard_on_the_board(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Chán quá mà nhắt mình uống nước lúc 8 giờ tối mai.', 'Chán quá mà nhắc mình uống nước lúc 8 giờ tối mai.'),
    ('Nhất mình gọi mẹ lúc 7 giờ tối nay.', 'nhắc mình gọi mẹ lúc 7 giờ tối nay.'),
    ('À mà tạo sức mình lịch đi khám.', 'À mà tạo giúp mình lịch đi khám.'),
    ('Người vui nhất mình từng gặp lúc 8 giờ.', 'Người vui nhất mình từng gặp lúc 8 giờ.'),
    ('Nhất mình rồi đấy.', 'Nhất mình rồi đấy.'),
])
def test_command_words_heard_wrong_are_written_back(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Thuê đi.', 'Hủy đi.'), ('Gởi đi.', 'Hủy đi.'), ('Thuê đi một căn nhà.', 'Thuê đi một căn nhà.'),
    ('Sóa nhấp nhở tưới lan.', 'Xóa nhắc nhở tưới lan.'),
    ('1 tiếng đữa nhắc mình tắt bếp.', '1 tiếng nữa nhắc mình tắt bếp.'),
])
def test_cancel_and_reminder_words_heard_wrong(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Xóa ly tập gym.', 'Xóa lịch tập gym.'), ('Xóa ly nước này đi.', 'Xóa ly nước này đi.'),
    ('Nhắc mình 8 giờ giữ sáng mai.', 'Nhắc mình 8 giờ rưỡi sáng mai.'),
    ('Khuỳ đi.', 'Hủy đi.'), ('Hãy nhớ là bình thích nghe nhạc.', 'Hãy nhớ là mình thích nghe nhạc.'),
])
def test_more_words_heard_wrong(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Đạo lịch bi chợ ngày 29 tháng 1.', 'Tạo lịch đi chợ ngày 29 tháng 1.'),
    ('Xóa lịch bi a.', 'Xóa lịch bi a.'), ('Nửa tiền nữa nhắc mình tắt bếp.', 'Nửa tiếng nữa nhắc mình tắt bếp.'),
    ('Sáng mai sáu sở gọi mình dậy.', 'Sáng mai sáu giờ gọi mình dậy.'),
    ('Đặt báo thước 6 giờ sáng mai.', 'Đặt báo thức 6 giờ sáng mai.'),
    ('Tiến độ kế hoạch của bình sao rồi?', 'Tiến độ kế hoạch của mình sao rồi?'),
])
def test_words_heard_wrong_in_the_long_run(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Tối nay bình có bận gì không?', 'Tối nay mình có bận gì không?'),
    ('Quân tên mình đi.', 'Quên tên mình đi.'), ('Bạn Bình đang làm gì?', 'Bạn Bình đang làm gì?'),
])
def test_self_words_heard_as_names(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Tối mai 8 giờ nhất mình gọi cho mẹ.', 'Tối mai 8 giờ nhắc mình gọi cho mẹ.'),
    ('Anh hấp mình 15 phút nữa tắt bếp.', 'nhắc mình 15 phút nữa tắt bếp.'),
    ('Rời lịch đá bóng sang 6 giờ.', 'Dời lịch đá bóng sang 6 giờ.'),
    ('Toán lịch đá bóng đi.', 'Xóa lịch đá bóng đi.'), ('Toán lịch thi hôm nào?', 'Toán lịch thi hôm nào?'),
])
def test_commands_heard_wrong_in_the_long_run(heard, expected):
    assert restore_session_word(heard) == expected


@pytest.mark.parametrize('heard,expected', [
    ('Chủ nghĩa mình có bận không?', 'Chủ nhật mình có bận không?'),
    ('Hãy nhớ tên bình là Thắng.', 'Hãy nhớ tên mình là Thắng.'), ('Quên tên bình đi.', 'Quên tên mình đi.'),
    ('Chủ nghĩa lãng mạn là gì?', 'Chủ nghĩa lãng mạn là gì?'),
])
def test_day_and_self_words_heard_wrong(heard, expected):
    assert restore_session_word(heard) == expected


def test_a_reminder_lead_heard_as_anh_ap():
    assert restore_session_word('Anh áp mình 15 phút nữa tắt bếp nha.') == 'nhắc mình 15 phút nữa tắt bếp nha.'
