# Chat AI + Roblox Studio Bridge

Ứng dụng chat AI có thể đọc selection trong Roblox Studio và dựng nhiều object cùng lúc. Sau khi bridge xác thực lệnh, plugin tự áp dụng; không còn bước bấm **Apply/Reject**. Có thể dùng **Ctrl+Z** trong Studio để undo thao tác vừa dựng. Các loại hỗ trợ gồm Model, Part, VehicleSeat, Attachment, constraint, GUI cơ bản, SpecialMesh dùng asset có sẵn và animation draft. Mỗi lần dựng tối đa 80 object.

Script/LocalScript do AI tạo được đặt trong `ServerStorage`, để `Enabled = false` và mở trong Script Editor cho ông xem. Plugin không tự bật hoặc chạy script. Hãy tự kiểm tra code trước khi chuyển nó sang service đang chạy. Keyframe animation chỉ là bản nháp; publish animation và chạy thử trên rig vẫn cần thao tác trong Studio. Xe có thể cần tune constraint và script điều khiển trước khi lái được.

## Cấu hình Render

Deploy repo này thành Web Service trên Render, dùng `render.yaml`. Trong Render, mở service → **Environment** và thêm:

- `FOSTA_API_KEY`: API key của dịch vụ FOSTA.
- `CHAT_PASSWORD`: mật khẩu đăng nhập web chat.
- `ROBLOX_BRIDGE_TOKEN`: chuỗi bí mật dùng chung với plugin Studio.
- `SUPABASE_URL`: URL project Supabase.
- `SUPABASE_SECRET_KEY`: Secret key Supabase bắt đầu bằng `sb_secret_`; chỉ dùng ở backend.

Username mặc định là `admin`; `FOSTA_BASE_URL` đã khai báo trong `render.yaml`. Sau khi thêm hoặc sửa biến môi trường, deploy lại service.

## Tạo bảng lịch sử trong Supabase

Đây là đoạn SQL cần chạy. Nó **chỉ tạo hai bảng và index**, rồi bật Row Level Security; không xóa dữ liệu hiện có.

1. Mở project Supabase của ông.
2. Chọn **SQL Editor** ở thanh bên trái, rồi bấm **New query**.
3. Dán toàn bộ đoạn dưới vào cửa sổ query và bấm **Run**.

```sql
create table if not exists public.conversations (
	id uuid primary key,
	owner text not null,
	title text not null,
	model text not null,
	created_at timestamptz not null,
	updated_at timestamptz not null
);

create index if not exists conversations_owner_updated
	on public.conversations (owner, updated_at desc);

create table if not exists public.messages (
	id bigint generated always as identity primary key,
	conversation_id uuid not null references public.conversations(id) on delete cascade,
	role text not null check (role in ('user', 'assistant')),
	display_text text not null,
	context_text text not null,
	image_urls jsonb not null default '[]'::jsonb,
	created_at timestamptz not null
);

create index if not exists messages_conversation_id
	on public.messages (conversation_id, id);

alter table public.conversations enable row level security;
alter table public.messages enable row level security;
```

`conversations` lưu danh sách chat; `messages` lưu nội dung, context và ảnh đã thu nhỏ. Khi SQL chạy xong, lấy URL/key như sau:

- Lấy **Project URL** trong nút **Connect** của project rồi điền vào Render `SUPABASE_URL`.
- Mở **Settings → API Keys**, copy **Secret key** (bắt đầu bằng `sb_secret_`) vào Render `SUPABASE_SECRET_KEY`.
- Không dùng **Publishable key** cho `SUPABASE_SECRET_KEY`. Nếu project chỉ có key legacy `service_role`, code vẫn nhận qua biến `SUPABASE_SERVICE_ROLE_KEY`.

App gọi Supabase từ server bằng Secret key; key này không gửi xuống trình duyệt. Key có quyền cao và vượt qua RLS, nên chỉ dán trực tiếp vào Render Environment, tuyệt đối không gửi vào chat hoặc commit lên GitHub. Sau đó deploy lại Render. Các cuộc chat mới sẽ được lưu theo username và còn nguyên khi đóng trình duyệt hoặc deploy code mới.

Lịch sử Gradio cũ chỉ lưu trong browser và dữ liệu SQLite cũ không tự nhập sang Supabase. Từ bản này trở đi, nội dung chat và ảnh mới sẽ lưu server-side rồi được đưa lại vào context của model.

## Cài plugin Roblox Studio

1. Chép bản mới nhất `RobloxStudioPlugin.lua` vào thư mục Plugins của Roblox Studio. Trên Windows thường là `%LOCALAPPDATA%\Roblox\Plugins`. Thay file cũ, kiểm tra đuôi là `.lua` chứ không phải `.lua.txt`, rồi mở lại Studio.
2. Lấy URL service Render, dạng `https://ten-app.onrender.com`.
3. Trong Studio mở **Plugins → Chat AI → ChatBridge**. Nhập URL HTTPS và đúng giá trị `ROBLOX_BRIDGE_TOKEN` từ Render, rồi bấm **Connect**.
4. Đăng nhập web chat bằng username/mật khẩu đã cấu hình. Nhờ AI dựng scene, xe mẫu, GUI hoặc animation draft.
5. Khi chat báo đã gửi lệnh, plugin sẽ tự dựng sau vài giây. Xem kết quả/trạng thái trong cửa sổ plugin. Có thể dùng **Ctrl+Z** ngay trong Studio để undo.

Plugin gửi tên, đường dẫn và một số property của selection lên chat khi đang kết nối. Chỉ plugin có bridge token đúng mới gọi được bridge. Ngắt kết nối khi không dùng.

## Chạy trên máy

Cài các package trong `requirements.txt`, đặt `FOSTA_API_KEY`, `SUPABASE_URL` và `SUPABASE_SECRET_KEY`, rồi chạy `python app.py`. Mở `http://127.0.0.1:7860`. Nếu thử Roblox Studio local, cần đặt thêm `ROBLOX_BRIDGE_TOKEN`. Khi không có `PORT`, đăng nhập web có thể không bật.
