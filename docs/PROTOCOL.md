# Giao thức và thông số

Nguồn: phân tích ngược `ebx.exe` (VB6, v1.06.0006). Mục có ✅ đã kiểm chứng trên máy thật.

## Máy
- **EBC-X0510A**, 8 kênh, có khay pin. Mã nhận dạng `0x18`, byte phiên bản `0x21`, địa chỉ `0`. ✅
- Kết nối CH340, hiện là **COM6** (có thể đổi, nên tự dò). ✅
- Giới hạn theo `ebx.exe`: **10 A, 4,55 V mỗi kênh, bước 0,01 A**.
- Đèn vàng mỗi kênh tự sáng khi sạc/xả, không có lệnh riêng. ✅

## Serial
`9600 baud, parity chẵn, 8 bit, 1 stop`, DTR bật, RTS tắt. ✅

## Khung lệnh ✅
`FA | địa chỉ | loại | số byte payload | payload | checksum | F8`
- checksum = XOR các byte payload, rồi `mod 240`.
- Số 16 bit dùng cơ số 240: `hi = v // 240`, `lo = v % 240`.
- Một khung mang được lệnh dừng cho nhiều kênh, xen với khối đọc của kênh khác: đã thử 3 và 8 kênh, trả lời sau 0,06–0,10 s. ✅ Nhiều lệnh **chạy** trong một khung: chưa thử.
- Payload gồm 8 khối theo thứ tự kênh 1→8. Kênh không ra lệnh thì gửi khối đọc `55`.

| Lệnh | Khối gửi | Khối trả về | Trạng thái |
|---|---|---|---|
| Nhận dạng | Cả khung: `FA addr 00 01 22 22 F8` | 17 byte: [5] mã máy, [6] phiên bản, [7..14] cờ có kênh | ✅ |
| Đọc | `55` | 10 byte: `55 run I(2) V(2) cap(2) energy(2)` | ✅ |
| Chạy | `33 (10+mode) I(2) V(2) cutoff(2)` | `33 01` | ✅ |
| Dừng | `66 00` | `66 01` | ✅ |
| Hiệu chuẩn (đoán) | `77 loại giá-trị(2)` | ? | ❌ Không dùng |

`mode`: 0 = D-CC (xả, V là áp ngắt, cutoff = 0) ✅; 1 = C-CV (sạc, V là trần áp, cutoff là dòng ngắt) ✅.

## Thang đo của X0510 — LỆNH ĐẶT VÀ SỐ ĐỌC KHÁC NHAU
| Đại lượng | Khi đặt | Khi đọc |
|---|---|---|
| Dòng | ×100 (0,10 A → 10) ✅ đúng ở 0,1 / 0,2 / 0,5 / 1,0 A khi **bắt đầu từ trạng thái dừng** | **×0,001 A** (100 → 0,100 A) ✅ |
| Áp | ×100 (2,80 V → 280) | ×0,001 V ✅ |
| Dòng ngắt | ×100 | – |
| Dung lượng / năng lượng | – | ×0,001 Ah / Wh ✅ |

Số đọc lớn đổi thang (theo code cũ, chưa thử): áp ≥ `0x8000` thì trừ `0x8000`, ×0,01. Dung lượng/năng lượng ≥ `0x8000` thì trừ, ×0,01; ≥ `0xD000` thì trừ `0xD000`, ×0,1.
Model khác có thể có thang khác, nên không dùng lại các thang này khi chưa kiểm tra.

Ví dụ: xả kênh 1, 0,10 A, ngắt 2,80 V
`FA 00 01 0F 33 10 00 0A 01 28 00 00 55 55 55 55 55 55 55 55 F8`

## Thời gian ✅
- Đọc 8 kênh: thường ~140 ms, chậm nhất ~310 ms. **Chu kỳ 0,5 s luôn kịp**; 0,25 s thỉnh thoảng trễ.
- Số đo có vẻ chỉ cập nhật khoảng 0,5 s một lần (suy đoán).
- **Không lấy mẫu 10 ms được:** 9600 baud, 11 bit mỗi byte là ~870 byte/s, nên 10 ms chỉ truyền ~9 byte; một lần đọc 8 kênh cần ~100 byte.
- Sau lệnh chạy, lần đọc đầu có thể vẫn 0 A. Sau lệnh dừng, dòng về 0 trong ~0,8 s.
- Dung lượng máy trả về chỉ tới 1 mAh và **reset về 0 ở mỗi lệnh chạy mới**, nên PC phải tự tích phân và cộng dồn.
- Từ lệnh chạy tới lúc đọc thấy dòng: ~0,7–1,1 s.

## Đổi dòng khi đang chạy ❌ Máy không hỗ trợ
- Gửi `33` với dòng mới khi kênh **đang chạy**: máy trả `33 01`, reset dung lượng, nhưng **giữ dòng cũ** (0,1 → 0,2 và 0,2 → 1,0 A).
- Gửi `66` rồi `33` ngay sau đó (dưới 0,5 s): cả hai được nhận nhưng vẫn **giữ dòng cũ**.
- ✅ **Cách đúng:** gửi `66`, đọc tới khi `run = 0` **và** `I = 0`, rồi mới gửi `33`. Chỉ `run = 0` là chưa đủ để kết luận dòng đã tắt.
- Thời gian đo được (3 lần): thấy 0 A sau ~0,87 s, thấy dòng mới sau ~1,9 s tính từ lệnh dừng. Dòng thật tắt trong khoảng 1–2 s; số đo có độ trễ nên chưa biết chính xác hơn.
- **Không được coi `33 01` là dòng đã đổi.** Luôn so dòng đọc với dòng đặt, lệch thì báo lỗi kênh.

## Máy giả lập đang giả định (chưa đo trên máy thật)
- Gửi lệnh khi đang chạy: áp ngắt và chiều sạc/xả cũng giữ như cũ (mới đo với dòng).
- Mọi khung hợp lệ đều tính là "còn liên lạc".
- Đường áp của cell chỉ là gần đúng, không dùng để đánh giá cell.

## Mất liên lạc ✅ (7a, 7c)
Máy tự dừng khi PC im lặng. Theo năng lượng máy báo (6 mWh ở 0,2 A), nó còn chạy khoảng **25–30 s** sau lần liên lạc cuối rồi mới dừng. Đây là số ước tính, chưa đo trực tiếp.
- Khi đang chạy phải đọc đều (mặc định 0,5 s). Nghẽn quá ~20 s là có nguy cơ máy tự dừng, và phải báo lỗi kênh.
- Dung lượng và năng lượng vẫn đọc được sau khi máy tự dừng, dùng được cho resume.
- Rút cáp USB ~11,5 s (7b, 1 lần): máy **vẫn xả**, cắm lại cùng cổng vẫn là COM6, dung lượng/năng lượng cộng tiếp, không reset. Vậy mất kết nối ngắn thì nối lại và chạy tiếp được.
- Rút cáp ~62 s (7c, 1 lần): máy đã tự dừng, dung lượng/năng lượng vẫn đọc được.
- Thời gian chạy thêm tính từ mWh máy báo: 7a khoảng 26–31 s, 7c khoảng 27–33 s, nên lấy **~30 s**. Chưa bấm giờ trực tiếp. Không thấy lệnh nào để chỉnh thời gian này.
- Khi rút cáp, cổng đang mở báo lỗi `port is closed`; phải tạo lại cổng sau khi cắm.

## Phân vai
Máy chỉ chạy một lệnh và tự dừng ở ngưỡng ngắt. Step, nghỉ, vòng lặp, giới hạn thời gian đều do PC.

## Cell thử: Haidi HDCF26700 (LiFePO4)
| Thông số | Giá trị |
|---|---|
| Dung lượng / áp danh định | 4,0 Ah / 3,2 V |
| Áp sạc | 3,65 V, không quá 3,70 V |
| Áp xả cạn | 2,0 V |
| Dòng chuẩn / tối đa | 4 A / 12 A |
| Dòng ngắt CV | 0,08 A (0,02C) |
| Nhiệt độ sạc / xả | 0–45 °C / −10–60 °C |
| Nội trở | ≤ 16 mΩ (AC 1 kHz) |

Giới hạn đã duyệt khi thử giao thức: 0,1 A (bước 6 lên 0,2 A); trần sạc 3,50 V; ngắt xả 2,80 V; tự dừng ngoài 3,00–3,60 V, quá 0,30 A hoặc 3 lần đọc lỗi liên tiếp; chỉ bắt đầu khi áp nghỉ 3,00–3,40 V.
