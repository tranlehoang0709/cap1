'use client';
import Link from 'next/link';
import { Button } from '@/components/ui/button';
export default function ErrorPage({ error, reset }: {
    error: Error & { status?: number; code?: string };
    reset: () => void;
}) {
    const msg = error?.message || '';
    const isRateLimited =
        error?.status === 429 ||
        error?.code === 'RATE_LIMITED' ||
        /429|quá nhiều yêu cầu|Too Many Requests|Throttler/i.test(msg);
    return (
        <main className="error-page">
            <h1>{isRateLimited ? 'Hệ thống đang tạm giới hạn tốc độ' : 'Chưa thể mở trang'}</h1>
            <p>
                {isRateLimited
                    ? 'Bạn vừa gửi nhiều yêu cầu liên tiếp. Vui lòng chờ vài giây rồi bấm Thử tải lại. Dữ liệu của bạn vẫn an toàn.'
                    : 'Không thể tải dữ liệu lúc này. Vui lòng kiểm tra kết nối mạng rồi thử lại. Không có thao tác nào được tự động gửi lại.'}
            </p>
            <Button onClick={reset}>Thử tải lại</Button>
            <Link href="/login">Đăng nhập lại</Link>
        </main>
    );
}
