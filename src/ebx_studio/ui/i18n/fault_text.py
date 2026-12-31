"""Why a channel stopped, in words."""

from ebx_studio.core.faults import Fault, FaultCode

_TEXT: dict[str, dict[FaultCode, str]] = {
    "vi": {
        FaultCode.LINK_LOST: "Mất kết nối với máy, kênh đã dừng trong lúc đó",
        FaultCode.BAD_DATA: "Dữ liệu từ máy bị lỗi liên tục, kênh đã dừng trong lúc đó",
        FaultCode.CELL_MISSING: "Không có cell hoặc cell bị tháo ({actual:.3f} V)",
        FaultCode.OVER_VOLTAGE: "Quá áp: {actual:.3f} V, giới hạn {limit:.3f} V",
        FaultCode.UNDER_VOLTAGE: "Thấp áp: {actual:.3f} V, giới hạn {limit:.3f} V",
        FaultCode.OVER_CURRENT: "Quá dòng: {actual:.3f} A, giới hạn {limit:.3f} A",
        FaultCode.OVER_CAPACITY: "Quá dung lượng: {actual:.3f} Ah, giới hạn {limit:.3f} Ah",
        FaultCode.OVER_TIME: "Quá thời gian: {actual:.0f} s, giới hạn {limit:.0f} s",
        FaultCode.CURRENT_MISMATCH: "Dòng thực {actual:.3f} A lệch dòng đặt {limit:.3f} A",
        FaultCode.NO_CURRENT: "Đã ra lệnh chạy nhưng không có dòng",
        FaultCode.STOPPED_EARLY: "Máy tự dừng ở {actual:.3f} V, trước ngưỡng {limit:.3f} V",
        FaultCode.COMMAND_REJECTED: "Máy không nhận lệnh",
        FaultCode.NEVER_FULL: "Pulse đã sạc khoảng {limit:.1f} Ah mà chưa tới áp tối đa",
        FaultCode.STOP_FAILED: "KHÔNG DỪNG ĐƯỢC KÊNH. Tháo cell hoặc ngắt nguồn máy",
        FaultCode.INTERNAL_ERROR: "Lỗi trong phần mềm, đã ra lệnh dừng kênh",
    },
    "en": {
        FaultCode.LINK_LOST: "Lost contact with the tester; the channel stopped meanwhile",
        FaultCode.BAD_DATA: "Repeated bad data from the tester; the channel stopped meanwhile",
        FaultCode.CELL_MISSING: "No cell, or the cell was removed ({actual:.3f} V)",
        FaultCode.OVER_VOLTAGE: "Over-voltage: {actual:.3f} V, limit {limit:.3f} V",
        FaultCode.UNDER_VOLTAGE: "Under-voltage: {actual:.3f} V, limit {limit:.3f} V",
        FaultCode.OVER_CURRENT: "Over-current: {actual:.3f} A, limit {limit:.3f} A",
        FaultCode.OVER_CAPACITY: "Over-capacity: {actual:.3f} Ah, limit {limit:.3f} Ah",
        FaultCode.OVER_TIME: "Took too long: {actual:.0f} s, limit {limit:.0f} s",
        FaultCode.CURRENT_MISMATCH: "Current is {actual:.3f} A but {limit:.3f} A was set",
        FaultCode.NO_CURRENT: "Told to run, but no current flowed",
        FaultCode.STOPPED_EARLY: "Tester stopped at {actual:.3f} V, before the {limit:.3f} V limit",
        FaultCode.COMMAND_REJECTED: "The tester did not accept the command",
        FaultCode.NEVER_FULL: "The pulse charged about {limit:.1f} Ah without getting full",
        FaultCode.STOP_FAILED: "CHANNEL DID NOT STOP. Remove the cell or cut the tester's power",
        FaultCode.INTERNAL_ERROR: "Software error; the channel was told to stop",
    },
}


def fault_text(fault: Fault, language: str) -> str:
    return _TEXT[language][fault.code].format(actual=fault.actual, limit=fault.limit)
