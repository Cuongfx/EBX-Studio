# Định dạng file .tf

Suy ra từ **một** file (`HAIDI_3C_pink05_seed105.tf`, 23129 byte), khớp hết từng byte. Chưa đối chiếu với phần mềm gốc. Đọc ở `importers/tf_file.py`, đổi thành quy trình ở `templates/tf_program.py`. Gặp nội dung lạ thì từ chối và báo số lệnh, không đoán.

## Cấu trúc (little-endian)
- Đầu file `BettaTestFile`; 1145: u32 số lệnh; 1153: lệnh đầu tiên. Ngưỡng bảo vệ của cả file (có vẻ 1,9 V / 3,8 V / 20 A) **không đọc**, app dùng ngưỡng của loại cell.
- Lệnh thường: u16 loại, u16 đơn vị, f32 giá trị, u32 số điều kiện, các điều kiện, 8 byte 0.
- Điều kiện (20 byte): u16 đại lượng, u16 đơn vị, u32 so sánh (1 là ≥, 2 là ≤), f64 giá trị, u32 lệnh nhảy tới (`7FAFAFAF` là không).
- Loại: 1 sạc CC, 2 xả CC, 4 sạc CV, 11 nghỉ, 12 profile, 10 lặp (u32 lệnh đầu, u32 số lần, 12 byte 0).
- Đại lượng: 1 thời gian (ms), 2 dòng, 3 áp, 8 áp (trong profile), 12 (đơn vị 15, giá trị 60): nhiệt độ, bỏ qua không báo vì máy không có cảm biến (người dùng quyết định, 2026-12-29).
- Profile: sau lệnh có u32 10, u32 số dòng; mỗi dòng u16 0, u16 2, f32 A, u32 thời điểm kết thúc (ms). Số dương là **sạc**.

## Đổi sang máy này
- Dòng trên mức tối đa thì hạ xuống mức đó. Profile nhân đều cho đỉnh vừa mức tối đa, rồi gộp theo đoạn.
- CC rồi CV gộp thành một step sạc CC-CV; CC đứng riêng là kiểu CC. Profile rồi CV gộp thành một Pulse CC-CV. Khác máy gốc: hết profile mà chưa tới áp thì chạy lại profile, không sang CV ngay (người dùng chọn). CV đứng riêng thì dùng dòng tối đa.
- "Áp ≥ X" tính là đạt ở X − 0,01 V, vì máy giữ áp chứ không vượt.
- Chọn được từ lệnh nào đến lệnh nào.
- OCV, HPPC và profile thành step gộp OCV, HPPC, Pulse: file mẫu còn 8 dòng.
- HPPC chạm áp ngắt khi hạ SOC thì nhảy tới phần sau HPPC (người dùng đã chọn). Máy gốc thì chạy tiếp mức sau.

## Gom thành form (`templates/tf_parts.py`)
- Nhận ra OCV (sạc đầy, xả chậm, có thể thêm sạc chậm), HPPC (xung và bước hạ SOC; bước dài nhất là hạ SOC), sạc nhanh theo profile, và vòng lặp cả file.
- Còn lệnh thừa, hoặc ghép lại không giống hệt, thì không gom: chỉ chọn theo số lệnh.
- Dòng hạ xuống mức của máy ngay khi nạp.

## Ghi file (`exporters/tf_file.py`)
- Phần đầu file (1145 byte, có cài đặt chưa rõ nghĩa) chép nguyên từ file gốc, nên chỉ xuất được từ một file `.tf` đã nạp.
- Ghi lại file mẫu giống hệt từng byte. Ngưỡng nhiệt 60 được ghi như file gốc để dùng trên máy gốc.
- File mẫu bản 10 A: `profiles/HAIDI_3C_pink05_seed105_max10A.tf`. **Chưa mở thử bằng phần mềm gốc.**
