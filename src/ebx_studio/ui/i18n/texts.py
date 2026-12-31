"""All interface text, Vietnamese and English side by side."""

LANGUAGES = {"vi": "Tiếng Việt", "en": "English"}

_TEXT: dict[str, tuple[str, str]] = {
    # Navigation
    "nav.dashboard": ("Tổng quan", "Overview"),
    "nav.program": ("Quy trình", "Programs"),
    "nav.history": ("Lịch sử", "History"),
    "nav.settings": ("Cài đặt", "Settings"),
    "stop_all": ("Dừng tất cả", "Stop all"),
    "stop_all.ask": (
        "Dừng mọi kênh đang chạy trên tất cả các máy?",
        "Stop every running channel on all testers?",
    ),
    # Common
    "ok": ("Đồng ý", "OK"),
    "cancel": ("Hủy", "Cancel"),
    "save": ("Lưu", "Save"),
    "dont_save": ("Không lưu", "Don't save"),
    "replace": ("Ghi đè", "Replace"),
    "undo": ("Hoàn tác", "Undo"),
    "redo": ("Làm lại", "Redo"),
    "delete": ("Xóa", "Delete"),
    "add": ("Thêm", "Add"),
    "edit": ("Sửa", "Edit"),
    "close": ("Đóng", "Close"),
    "back": ("Quay lại", "Back"),
    "name": ("Tên", "Name"),
    "error": ("Không làm được", "Something went wrong"),
    "channel": ("Kênh {n}", "Channel {n}"),
    "voltage": ("Điện áp", "Voltage"),
    "current": ("Dòng điện", "Current"),
    "capacity": ("Dung lượng", "Capacity"),
    "energy": ("Năng lượng", "Energy"),
    "time": ("Thời gian", "Time"),
    "step_capacity": ("Dung lượng (step này)", "Capacity (this step)"),
    "step_energy": ("Năng lượng (step này)", "Energy (this step)"),
    "step_time": ("Thời gian (step này)", "Time (this step)"),
    "this_step": ("Của step đang chạy", "Of the current step"),
    "cycle": ("Chu kỳ {text}", "Cycle {text}"),
    "since_start": ("Từ lúc Start: {time}", "Since start: {time}"),
    "time_left": ("Còn khoảng {time}", "About {time} left"),
    "chart.all": ("Xem toàn bộ", "Show all"),
    "notify.finished": ("đã chạy xong", "finished"),
    # Channel states
    "state.disconnected": ("Mất kết nối", "Disconnected"),
    "state.empty": ("Không có cell", "No cell"),
    "state.ready": ("Sẵn sàng", "Ready"),
    "state.charging": ("Đang sạc", "Charging"),
    "state.discharging": ("Đang xả", "Discharging"),
    "state.resting": ("Nghỉ", "Resting"),
    "state.switching": ("Đang chuyển", "Switching"),
    "state.paused": ("Tạm dừng", "Paused"),
    "state.finished": ("Hoàn tất", "Finished"),
    "state.stopped": ("Đã dừng", "Stopped"),
    "state.fault": ("Lỗi", "Fault"),
    # Links
    "link.none": ("Đang kết nối…", "Connecting…"),
    "link.connected": ("Đã kết nối", "Connected"),
    "link.lost": ("Mất kết nối, đang thử lại", "Disconnected, retrying"),
    "link.bad_data": ("Dữ liệu lỗi", "Bad data"),
    "link.wrong_device": ("Không phải máy X0510A", "Not an X0510A tester"),
    # Channel actions
    "run": ("Chọn quy trình…", "Choose program…"),
    "change": ("Đổi…", "Change…"),
    "clear": ("✕", "✕"),
    "clear.long": ("Gỡ quy trình", "Clear program"),
    "tip.clear": ("Gỡ quy trình khỏi kênh này", "Takes the program off this channel"),
    "change.long": ("Đổi quy trình…", "Change program…"),
    "no_program": ("Chưa đặt quy trình", "No program set"),
    "tip.run": (
        "Chọn quy trình, rồi chạy ngay hoặc để đó chạy sau",
        "Choose a program, then start it now or keep it for later",
    ),
    "tip.change": ("Đặt quy trình khác cho kênh này", "Set another program for this channel"),
    "tip.start": (
        "Xem lại, gõ tên lưu rồi chạy quy trình đã đặt",
        "Check, name and start the program that is set",
    ),
    "tip.pause": ("Ngắt dòng, chạy tiếp được sau", "Turns the current off; can be resumed"),
    "tip.resume": ("Chạy tiếp từ chỗ đang dở", "Goes on from where it was"),
    "tip.skip": ("Kết thúc step này, sang step kế", "Ends this step and goes to the next one"),
    "tip.goto": ("Sang một step bất kỳ", "Goes to any step"),
    "tip.stop": ("Dừng hẳn, không chạy tiếp được", "Ends the run; it cannot be resumed"),
    "tip.stop_all": (
        "Dừng hẳn mọi kênh của mọi máy",
        "Ends every run on every tester",
    ),
    "tip.assign": (
        "Đặt quy trình vào kênh nhưng chưa chạy. Bấm Bắt đầu trên kênh khi muốn chạy.",
        "Sets the program without running it. Press Start on the channel when ready.",
    ),
    "tip.run_start": ("Đặt quy trình và chạy ngay", "Sets the program and starts it now"),
    "start": ("Bắt đầu", "Start"),
    "start.ask": ("Bắt đầu {channel}?", "Start {channel}?"),
    "start.program": ("Quy trình: {name}, {steps} step", "Program: {name}, {steps} steps"),
    "start.edited": (
        "Quy trình này đã được sửa sau khi đặt cho kênh.",
        "This program was edited after it was set for the channel.",
    ),
    "start.newer": (
        "Chạy bản mới (bỏ chọn để chạy bản đã đặt)",
        "Run the new version (clear this to run the one that was set)",
    ),
    "start.newer_invalid": (
        "Bản mới còn lỗi nên chỉ chạy được bản đã đặt.",
        "The new version has problems, so only the one that was set can run.",
    ),
    "saved_as": ("Lưu thành: {name}", "Saved as: {name}"),
    "start.gives_up": (
        "⚠ Đang có bài test bị ngắt, còn chạy tiếp được:\n{places}\n"
        "Bắt đầu bài mới thì không chạy tiếp bài cũ được nữa. Dữ liệu cũ vẫn giữ.",
        "⚠ An interrupted run could still be resumed on:\n{places}\n"
        "Starting a new one gives that up. Its data is kept.",
    ),
    "name.label": ("Tên lưu file", "Name to save under"),
    "name.result": ("Sẽ lưu thành:", "Will be saved as:"),
    "name.taken": ("⚠ {n} tên đã có dữ liệu cũ.", "⚠ {n} name(s) already hold older data."),
    "name.change": ("Đổi tên khác", "Change the name"),
    "name.replace.ask": (
        "Đã có dữ liệu cũ với tên:\n{names}\n\nGhi đè sẽ xóa hẳn dữ liệu cũ trong app.",
        "There already is data saved as:\n{names}\n\nReplacing deletes that older data for good.",
    ),
    "start_all": ("Bắt đầu mọi kênh đã đặt ({n})", "Start all channels that are set ({n})"),
    "start_many.ask": ("Bắt đầu {n} kênh?", "Start {n} channel(s)?"),
    "stop_many.ask": (
        "Dừng {n} kênh? Không chạy tiếp được.",
        "Stop {n} channel(s)? They cannot be resumed.",
    ),
    "group.title": ("Đã chọn {n} kênh", "{n} channels selected"),
    "group.start": ("Bắt đầu các kênh đã đặt quy trình", "Start those with a program set"),
    "group.clear": ("Bỏ chọn", "Clear selection"),
    "group.hint": (
        "Bấm đúp để mở kênh. Kéo chuột để chọn nhiều kênh, rồi bấm chuột phải.",
        "Double-click opens a channel. Drag to select several, then right-click.",
    ),
    "assign": ("Đặt quy trình / profile…", "Set program / profile…"),
    "assigned": ("Đã đặt: {name}", "Set: {name}"),
    "unassign": ("Bỏ quy trình đã đặt: {name}", "Clear the set program: {name}"),
    "unassign.none": ("Bỏ quy trình đã đặt", "Clear the set program"),
    "goto": ("Nhảy tới step…", "Jump to step…"),
    "goto.do": ("Nhảy", "Jump"),
    "goto.help": (
        "Step đang chạy (◀) sẽ kết thúc ngay và kênh chuyển sang step được chọn.",
        "The current step (◀) ends at once and the channel moves to the chosen one.",
    ),
    "detail": ("Xem chi tiết", "Show details"),
    "channel_history": ("Lịch sử kênh", "Channel history"),
    "pause": ("Tạm dừng", "Pause"),
    "resume": ("Chạy tiếp", "Resume"),
    "stop": ("Dừng", "Stop"),
    "skip": ("Bỏ qua step", "Skip step"),
    "stop.ask": ("Dừng {channel}? Không chạy tiếp được.", "Stop {channel}? It cannot be resumed."),
    "step_of": ("Step {n}/{total}", "Step {n}/{total}"),
    "different_cell": (
        "Áp cell bây giờ không khớp với lúc bị ngắt. Có thể cell đã bị đổi.\nVẫn chạy tiếp?",
        "The cell voltage does not match the moment of interruption."
        " The cell may have been swapped.\nResume anyway?",
    ),
    "missing_cell": ("Không thấy cell trong kênh này.", "There is no cell in this channel."),
    # Dashboard
    "no_testers.title": ("Chưa có máy nào", "No testers yet"),
    "no_testers.body": (
        "Thêm máy đang cắm USB, hoặc dùng máy giả lập để xem thử phần mềm.",
        "Add the tester on USB, or use a simulated one to try the app.",
    ),
    "add_tester": ("Thêm máy", "Add tester"),
    "add_demo": ("Dùng máy giả lập", "Use a simulated tester"),
    "demo_name": ("Máy giả lập", "Simulated tester"),
    "interrupted.banner": (
        "{n} lần chạy bị ngắt đột ngột và có thể chạy tiếp.",
        "{n} interrupted run(s) can be resumed.",
    ),
    "interrupted.open": ("Xem và khôi phục", "Review and restore"),
    "interrupted.title": ("Khôi phục lần chạy bị ngắt", "Restore interrupted runs"),
    "interrupted.help": (
        "Khôi phục sẽ đưa lần chạy về kênh ở trạng thái tạm dừng."
        " Cell chỉ chạy khi bấm Chạy tiếp trên kênh đó.",
        "Restoring puts the run back on its channel, paused."
        " Nothing flows until you press Resume on that channel.",
    ),
    "interrupted.restore_all": ("Khôi phục tất cả", "Restore all"),
    "interrupted.restore": ("Khôi phục", "Restore"),
    "interrupted.discard": ("Bỏ lần chạy này", "Give up this run"),
    # Run dialog
    "run.title": ("Đặt quy trình cho kênh", "Set a program"),
    "run.assign": ("Đặt, chạy sau", "Set, start later"),
    "run.program": ("Quy trình", "Program"),
    "run.cell": ("Loại pin", "Cell type"),
    "run.unsaved": ("{name} (bản đang soạn, chưa lưu)", "{name} (on screen, not saved)"),
    "run.start": ("Bắt đầu", "Start"),
    "run.not_ready": (
        "{channels}: chưa có cell hoặc chưa kết nối, chỉ đặt được, chưa chạy được.",
        "{channels}: no cell or not connected; it can be set but not started yet.",
    ),
    "run.no_program": (
        "Chưa có quy trình nào. Hãy soạn một quy trình trước.",
        "There are no programs yet. Write one first.",
    ),
    "run.summary": (
        "{steps} step, khoảng {time}. Dòng lớn nhất {current:.2f} A.",
        "{steps} steps, about {time}. Highest current {current:.2f} A.",
    ),
    "run.limits": (
        "Bảo vệ: {low:.2f}–{high:.2f} V, sạc tối đa {charge:g} A, xả tối đa {discharge:g} A",
        "Protection: {low:.2f}–{high:.2f} V, charge up to {charge:g} A, discharge {discharge:g} A",
    ),
    "run.pick_cell": ("– Hãy chọn loại pin –", "– Choose the cell type –"),
    "run.cell_first": (
        "Hãy chọn loại pin đang gắn, để app biết ngưỡng bảo vệ.",
        "Choose the type of the cells in the channels; it decides the protection.",
    ),
    "run.other_cell": (
        "⚠ Quy trình này soạn cho “{name}”. Kiểm tra lại áp và dòng.",
        "⚠ This program was written for “{name}”. Check its voltages and currents.",
    ),
    "run.not_for_cycling": (
        "⚠ Dòng tối đa của pin này, theo datasheet, không dùng cho test tuổi thọ.",
        "⚠ The datasheet gives the highest currents of this cell as not for cycle life.",
    ),
    "tip.cell.add": (
        "Tự nhập thông số và ngưỡng bảo vệ, đặt tên rồi lưu lại",
        "Enter its data and protection limits, name it and save it",
    ),
    # Programs
    "program.untitled": ("Quy trình mới", "New program"),
    "program.new": ("Tạo mới", "New"),
    "program.template": ("Tạo từ mẫu", "From template"),
    "program.open": ("Mở quy trình đã lưu", "Open saved program"),
    "program.name_needed": ("Hãy đặt tên cho quy trình.", "Give the program a name."),
    "program.discard.ask": (
        "Bỏ quy trình “{name}” đang soạn? Bản này chưa lưu.",
        "Discard the program “{name}”? It was never saved.",
    ),
    "tip.program.save": (
        "Ctrl+S. Gõ tên khác rồi lưu thì thành quy trình mới, bản cũ vẫn còn.",
        "Ctrl+S. With another name it is saved as a new program and the old one is kept.",
    ),
    "tip.program.delete": (
        "Xóa quy trình đang mở và làm trống màn hình soạn",
        "Deletes the program shown here and clears the screen",
    ),
    "tip.program.open": (
        "Mở, đổi tên, nhân đôi hoặc xóa quy trình đã lưu",
        "Open, rename, copy or delete saved programs",
    ),
    "library.title": ("Quy trình đã lưu", "Saved programs"),
    "library.manage": ("Quản lý…", "Manage…"),
    "library.search": ("Tìm theo tên", "Search by name"),
    "library.open": ("Mở", "Open"),
    "library.use": ("Chọn", "Use"),
    "library.rename": ("Đổi tên", "Rename"),
    "library.new_name": ("Tên mới", "New name"),
    "library.copy": ("Nhân đôi", "Duplicate"),
    "library.steps": ("{n} step", "{n} step(s)"),
    "library.name_taken": (
        "Đã có quy trình tên “{name}”. Hãy chọn tên khác.",
        "There already is a program called “{name}”. Choose another name.",
    ),
    "library.delete.ask": (
        "Xóa hẳn {n} quy trình?\n{names}\n\nDữ liệu đã đo trong Lịch sử vẫn giữ.",
        "Delete {n} program(s) for good?\n{names}\n\nMeasured data in History is kept.",
    ),
    "library.delete.channels": (
        "Cũng gỡ khỏi {n} kênh đang đặt quy trình này mà chưa chạy.",
        "It is also cleared from {n} channel(s) that have it set and are not running.",
    ),
    "program.unsaved.ask": (
        "Quy trình “{name}” chưa lưu. Lưu lại không?",
        "The program “{name}” is not saved. Save it?",
    ),
    "program.replace.ask": (
        "Đã có quy trình khác tên “{name}”. Ghi đè lên nó?",
        "There already is another program called “{name}”. Replace it?",
    ),
    "program.cell_gone": (
        "Loại pin “{name}” của quy trình này không còn. Hãy chọn lại loại pin.",
        "The cell type “{name}” of this program no longer exists. Choose the cell type again.",
    ),
    "program.saved": ("✓ Đã lưu", "✓ Saved"),
    "program.unsaved": ("● Chưa lưu", "● Not saved"),
    "program.empty": (
        "Chưa có step nào. Thêm step, hoặc tạo từ mẫu.",
        "No steps yet. Add one, or start from a template.",
    ),
    "program.preview": ("Dòng dự kiến", "Expected current"),
    "program.chart.hide": ("Ẩn biểu đồ", "Hide chart"),
    "program.chart.show": ("Hiện biểu đồ", "Show chart"),
    "program.chart.tip": ("Để phần sửa step cao hơn", "Gives the step form more room"),
    "program.preview.note": (
        "Ước tính khoảng {time}, bắt đầu từ cell đầy 50%.",
        "About {time}, estimated from a half-full cell.",
    ),
    "program.preview.more": ("Chỉ vẽ phần đầu.", "Only the beginning is shown."),
    "step.charge": ("Sạc", "Charge"),
    "step.discharge": ("Xả", "Discharge"),
    "step.rest": ("Nghỉ", "Rest"),
    "step.loop": ("Lặp", "Loop"),
    "step.pulse": ("Pulse", "Pulse"),
    "step.ocv": ("OCV", "OCV"),
    "step.hppc": ("HPPC", "HPPC"),
    "o.prepare": ("Sạc đầy", "Full charge"),
    "o.discharge": ("Xả chậm", "Slow discharge"),
    "o.charge": ("Sạc chậm", "Slow charge"),
    "o.rest": ("Nghỉ sau đó", "Rest after it"),
    "part_now": ("Đang chạy", "Now"),
    "detail.hppc": ("{levels} mức SOC, {pulses} xung", "{levels} SOC levels, {pulses} pulses"),
    "issue.pulse_incomplete": (
        "chọn file, đơn vị và chiều dòng",
        "choose a file, its unit and what positive means",
    ),
    "step.copy": ("Nhân đôi", "Duplicate"),
    "step.up": ("Lên", "Up"),
    "step.down": ("Xuống", "Down"),
    "step.current": ("Dòng", "Current"),
    "step.mode": ("Kiểu sạc", "Charge mode"),
    "mode.cc_cv": ("CC-CV", "CC-CV"),
    "mode.cc": ("CC", "CC"),
    "detail.charge_cc": ("CC {i} tới {v:g} V", "CC {i} to {v:g} V"),
    "p.until_full": (
        "Chạy profile, hết thì chạy lại từ đầu, tới khi đạt {v:g} V thì giữ áp cho tới {i}."
        " Báo lỗi nếu đã sạc gấp khoảng {ratio:g} lần dung lượng mà chưa đạt áp.",
        "Runs the profile, again from its start if needed, until {v:g} V, then holds that"
        " voltage down to {i}. A fault if about {ratio:g} times the capacity did not reach it.",
    ),
    "step.ceiling": ("Áp sạc tối đa", "Charge voltage"),
    "step.cutoff_current": ("Dòng ngắt", "Cutoff current"),
    "step.cutoff_voltage": ("Áp ngắt", "Cutoff voltage"),
    "step.duration": ("Thời gian nghỉ", "Rest time"),
    "step.back_to": ("Quay lại step", "Back to step"),
    "step.count": ("Tổng số lần chạy", "Total passes"),
    "step.max_time": ("Báo lỗi nếu quá", "Fault if longer than"),
    "step.end_when": ("Kết thúc sớm khi", "End early when"),
    "step.add_condition": ("Thêm điều kiện", "Add condition"),
    "step.when": ("Khi", "When"),
    "step.and": ("và", "and"),
    "step.next": ("sang step kế", "go to next step"),
    "step.goto": ("nhảy tới step {n}", "jump to step {n}"),
    "step.end": ("kết thúc", "finish"),
    "step.at_cutoff": ("Khi tới ngưỡng ngắt", "At the cutoff"),
    "step.sample": ("Lấy mẫu mỗi", "Save a sample every"),
    "step.sample.all": ("Dùng cho mọi step", "Use for all steps"),
    "step.sample.help": (
        "Nhanh nhất là 0,5 s vì máy chỉ được đọc mỗi 0,5 s. Mẫu đầu và mẫu cuối của step luôn"
        " được lưu. Bảo vệ và điều kiện kết thúc vẫn kiểm tra mỗi 0,5 s.",
        "0.5 s is the fastest, since the tester is read every 0.5 s. The first and last sample of"
        " a step are always saved. Protection and end conditions are still checked every 0.5 s.",
    ),
    "template.sample": (
        "cho mọi step, chỉnh riêng từng step trong Quy trình",
        "for all steps; set single steps under Programs",
    ),
    "step.pick": ("Chọn một step để sửa.", "Choose a step to edit."),
    "step.zero_off": ("0 là không dùng", "0 means unused"),
    "detail.charge": ("CC-CV {i} tới {v:g} V, ngắt {c}", "CC-CV {i} to {v:g} V, cutoff {c}"),
    "detail.discharge": ("{i} tới {v:g} V", "{i} to {v:g} V"),
    "detail.loop": ("từ step {n}, tổng {count} lần", "from step {n}, {count} passes"),
    "detail.time": ("tối đa {time}", "at most {time}"),
    "detail.sample": ("lấy mẫu {time}", "sample every {time}"),
    "detail.more": ("có điều kiện kết thúc", "has end conditions"),
    "q.voltage_v": ("Điện áp (V)", "Voltage (V)"),
    "q.current_abs_a": ("Dòng (A)", "Current (A)"),
    "q.elapsed_s": ("Thời gian (s)", "Time (s)"),
    "q.capacity_ah": ("Dung lượng (Ah)", "Capacity (Ah)"),
    "q.energy_wh": ("Năng lượng (Wh)", "Energy (Wh)"),
    "q.drop_from_peak_v": ("Sụt từ đỉnh áp (V)", "Drop from peak (V)"),
    # Program issues
    "issue.at": ("Step {n}: {text}", "Step {n}: {text}"),
    "issue.empty_program": ("Quy trình chưa có step nào", "The program has no steps"),
    "issue.capacity_needed": ("cần dung lượng cell để tính C", "needs the cell capacity for C"),
    "issue.current_out_of_range": (
        "dòng ngoài giới hạn (sạc {charge:g} A, xả {discharge:g} A)",
        "current is outside the limit ({charge:g} A charge, {discharge:g} A discharge)",
    ),
    "issue.voltage_out_of_range": (
        "áp phải trong khoảng {low:.2f}–{high:.2f} V",
        "voltage must be {low:.2f}–{high:.2f} V",
    ),
    "issue.cutoff_current_invalid": (
        "dòng ngắt phải từ 0,01 A và nhỏ hơn dòng sạc",
        "cutoff must be at least 0.01 A and below the charge current",
    ),
    "issue.duration_invalid": ("thời gian phải lớn hơn 0", "time must be above 0"),
    "issue.loop_invalid": (
        "vòng lặp phải quay về một step phía trước",
        "a loop must go back to an earlier step",
    ),
    "issue.goto_not_forward": ("chỉ nhảy tới step phía sau", "jumps may only go forward"),
    "issue.condition_invalid": ("điều kiện phải lớn hơn 0", "conditions must be above 0"),
    "issue.step_limit_invalid": ("giới hạn phải lớn hơn 0", "limits must be above 0"),
    "issue.sampling_invalid": (
        "thời gian lấy mẫu phải lớn hơn 0",
        "the sampling time must be above 0",
    ),
    "issue.limits_invalid": (
        "Ngưỡng bảo vệ của loại pin không hợp lệ",
        "The protection limits of the cell type are not valid",
    ),
    # Templates
    "template.title": ("Tạo từ mẫu", "Start from a template"),
    "template.create": ("Tạo quy trình", "Create program"),
    "template.capacity": ("Dung lượng và chu kỳ", "Capacity and cycle life"),
    "template.capacity.help": (
        "Sạc đầy, nghỉ, xả cạn, nghỉ. Lặp nhiều lần để đo tuổi thọ.",
        "Full charge, rest, full discharge, rest. Repeat it to measure cycle life.",
    ),
    "template.rate": ("Rate test", "Rate test"),
    "template.rate.help": (
        "Sạc như nhau, rồi xả lần lượt ở từng mức C.",
        "The same charge each time, then a discharge at each C-rate.",
    ),
    "template.ocv": ("OCV sạc và xả", "OCV charge and discharge"),
    "template.ocv.help": (
        "Sạc đầy, rồi xả và sạc với dòng rất nhỏ để lấy đường OCV.",
        "Full charge, then a very slow discharge and charge to trace the OCV curve.",
    ),
    "template.hppc": ("HPPC", "HPPC"),
    "template.hppc.help": (
        "Mỗi mức SOC gồm các xung, rồi một bước xả để hạ SOC. Mọi dòng trong bảng sửa riêng được."
        " Máy cần khoảng 2 giây để đổi dòng giữa hai step.",
        "Each state of charge has its pulses, then a discharge that lowers the SOC."
        " Every row can be set on its own."
        " The tester needs about 2 seconds to change current between steps.",
    ),
    "template.profile": ("Profile dòng từ file", "Current profile from a file"),
    "template.profile.help": (
        "File .txt hoặc .csv có 2 cột: thời gian (giây) và dòng. Máy không đổi được dòng khi đang"
        " chạy, nên dòng được lấy trung bình theo từng đoạn, giữa hai đoạn có khoảng 2 giây 0 A."
        " Cell cạn thì sang step kế.",
        "A .txt or .csv file with 2 columns: time (seconds) and current. The tester cannot change"
        " current while running, so the current is averaged over segments, with about 2 seconds"
        " at 0 A between them. An empty cell ends the step.",
    ),
    "p.file": ("File", "File"),
    "p.choose": ("Chọn file…", "Choose file…"),
    "p.unit": ("Đơn vị dòng trong file", "Unit of the current"),
    "p.positive": ("Số dương nghĩa là", "Positive values mean"),
    "p.pick": ("Hãy chọn", "Please choose"),
    "p.max_v": ("Áp sạc tối đa", "Charge voltage"),
    "p.min_v": ("Áp ngắt khi xả", "Discharge cutoff"),
    "p.segment": ("Độ dài mỗi đoạn", "Segment length"),
    "p.repeats": ("Số lần chạy profile", "Times to run the profile"),
    "program.none_saved": (
        "Chưa lưu quy trình nào. Tạo xong thì bấm Lưu.",
        "Nothing saved yet. Press Save after making a program.",
    ),
    "template.tf": ("File .tf", ".tf file"),
    "template.tf.help": (
        "Đọc các lệnh trong file .tf. Dòng vượt mức tối đa sẽ được hạ xuống; riêng profile thì thu"
        " nhỏ đều để giữ dạng sóng, gộp theo đoạn và nghỉ khoảng 2 giây giữa các đoạn.",
        "Reads the commands of a .tf file. Currents above the maximum are lowered; a profile is"
        " scaled evenly to keep its shape, averaged over segments, with about 2 seconds at 0 A"
        " between them.",
    ),
    "w.open": ("Mở file .tf…", "Open a .tf file…"),
    "w.choose": ("Chọn file .tf…", "Choose a .tf file…"),
    "w.max_current": ("Dòng tối đa", "Highest current"),
    "w.what": ("Phần cần chạy", "Part to run"),
    "w.whole": ("Cả file", "Whole file"),
    "w.range": ("Chọn theo số lệnh", "A range of commands"),
    "w.part.ocv": ("OCV", "OCV"),
    "w.part.hppc": ("HPPC", "HPPC"),
    "w.part.ageing": ("Sạc nhanh theo profile", "Fast charge with a profile"),
    "w.repeats": ("Số lần chạy cả file", "Times to run the whole file"),
    "w.save": ("Lưu cả file thành .tf…", "Save the whole file as .tf…"),
    "w.saved": ("Đã lưu {path}", "Saved {path}"),
    "w.lowered": ("Dòng đã hạ xuống tối đa {a:g} A.", "Currents were lowered to at most {a:g} A."),
    "w.not_recognised": (
        "File có phần khác OCV, HPPC và sạc nhanh nên không gom thành form được.",
        "The file has more than OCV, HPPC and fast charge, so it cannot be shown as forms.",
    ),
    "template.ageing.help": (
        "Mỗi chu kỳ: sạc theo profile tới áp tối đa, giữ áp tới dòng ngắt, nghỉ, xả, nghỉ.",
        "Each cycle: charge with the profile to the voltage, hold to the cutoff, rest, "
        "discharge, rest.",
    ),
    "a.profile": ("Profile", "Profile"),
    "w.first": ("Từ lệnh số", "From command"),
    "w.last": ("Đến lệnh số", "To command"),
    "w.read": ("Đọc được {n} lệnh.", "{n} commands read."),
    "w.bad_file": (
        "Không đọc được file này. Có thể file .tf không đúng định dạng, hoặc là phiên bản khác.",
        "This file cannot be read. It may not be a valid .tf file, or be another version.",
    ),
    "w.bad_command": (
        "Lệnh số {n} có nội dung app chưa hỗ trợ, nên không nạp để tránh chạy sai.",
        "Command {n} has something the app does not support, so it is not loaded.",
    ),
    "w.bad_range": (
        "Lệnh đầu phải đứng trước lệnh cuối.",
        "The first command must come before the last.",
    ),
    "w.cycle_outside": (
        "Lệnh {n} quay về lệnh {target}, nằm ngoài đoạn đã chọn.",
        "Command {n} goes back to command {target}, which is outside the chosen range.",
    ),
    "w.cycle": ("Lặp từ lệnh {n}, {count} lần", "Repeat from command {n}, {count} times"),
    "w.cv": ("Sạc giữ áp {v:g} V, ngắt {a:g} A", "Hold at {v:g} V, cutoff {a:g} A"),
    "w.profile": ("Sạc theo profile {n} điểm", "Charge profile of {n} points"),
    "w.at_most": ("tối đa {a:g} A", "at most {a:g} A"),
    "w.until": ("tới", "until"),
    "p.need_file": ("Hãy chọn file.", "Choose a file."),
    "p.need_meaning": (
        "Hãy chọn đơn vị dòng và số dương là sạc hay xả.",
        "Choose the unit, and whether positive values charge or discharge.",
    ),
    "p.summary": (
        "{points} điểm, {time}, từ {low:g} đến {high:g}. Gộp thành {segments} đoạn,"
        " chạy thật khoảng {real} mỗi lần.",
        "{points} points, {time}, from {low:g} to {high:g}. Averaged into {segments} segments,"
        " about {real} per run on the tester.",
    ),
    "p.problem.not_text": ("Đây không phải file văn bản.", "This is not a text file."),
    "p.problem.columns": ("Dòng {line}: cần đúng 2 cột.", "Line {line}: exactly 2 columns needed."),
    "p.problem.number": ("Dòng {line}: không phải số.", "Line {line}: not a number."),
    "p.problem.time_order": (
        "Dòng {line}: thời gian phải tăng dần.",
        "Line {line}: the time must increase.",
    ),
    "p.problem.too_short": ("Cần ít nhất 2 điểm.", "At least 2 points are needed."),
    "t.prepare_current": ("Dòng sạc đầy ban đầu", "Initial full charge"),
    "t.prepare_cutoff": ("Dòng ngắt khi sạc đầy ban đầu", "Initial charge cutoff"),
    "t.charge_current": ("Dòng sạc", "Charge current"),
    "t.discharge_current": ("Dòng xả", "Discharge current"),
    "t.cutoff": ("Dòng ngắt sạc", "Charge cutoff"),
    "t.max_v": ("Áp sạc tối đa", "Charge voltage"),
    "t.min_v": ("Áp ngắt xả", "Discharge cutoff"),
    "t.rest": ("Nghỉ giữa các step", "Rest between steps"),
    "t.rest_prepare": ("Nghỉ sau khi sạc đầy", "Rest after full charge"),
    "t.rest_discharge": ("Nghỉ sau khi xả", "Rest after discharge"),
    "t.rest_charge": ("Nghỉ sau khi sạc", "Rest after charge"),
    "t.cycles": ("Số chu kỳ", "Cycles"),
    "t.rates": ("Các mức C, cách nhau bằng dấu cách", "C-rates, separated by spaces"),
    "t.rates.bad": ("Mức C không đọc được: {text}", "Cannot read the C-rates: {text}"),
    "t.include_charge": ("Chạy cả đường OCV sạc", "Also trace the charge curve"),
    "t.levels": ("Số mức SOC", "States of charge"),
    "t.soc_step": ("Hạ SOC", "Lower SOC"),
    "t.level": ("Mức", "Level"),
    "t.kind": ("Loại", "Type"),
    "t.i": ("I", "I"),
    "t.v": ("V giới hạn", "V limit"),
    "t.pulse_time": ("Thời gian (s)", "Time (s)"),
    "t.pulse_rest": ("Nghỉ (s)", "Rest (s)"),
    "t.add_pulse": ("Thêm xung", "Add pulse"),
    "t.remove_pulse": ("Xóa xung", "Remove pulse"),
    "t.copy_first": ("Chép mức 1 cho mọi mức", "Copy level 1 to all levels"),
    # History
    "history.empty": ("Chưa có lần chạy nào được lưu.", "No runs have been saved yet."),
    "history.pick": ("Chọn một lần chạy để xem.", "Choose a run to look at."),
    "history.refresh": ("Tải lại", "Refresh"),
    "history.export": ("Xuất CSV", "Export CSV"),
    "history.exported": ("Đã xuất {n} dòng ra {path}", "Exported {n} rows to {path}"),
    "history.export.tip": (
        "Chọn nhiều dòng bằng Ctrl hoặc Shift để xuất cùng lúc",
        "Select several rows with Ctrl or Shift to export them together",
    ),
    "history.export_folder": ("Chọn thư mục để lưu CSV", "Choose a folder for the CSV files"),
    "history.exporting": ("Đang xuất CSV…", "Exporting CSV…"),
    "history.file_in_use": (
        "Không ghi được {path}. File có thể đang mở trong Excel; đóng nó rồi xuất lại.",
        "Cannot write {path}. It may be open in Excel; close it and export again.",
    ),
    "history.exported_many": ("Đã xuất {n} file vào {path}", "Exported {n} files to {path}"),
    "history.replace_files.ask": (
        "Thư mục đã có {n} file trùng tên:\n{names}\n\nGhi đè?",
        "The folder already has {n} file(s) of the same name:\n{names}\n\nReplace?",
    ),
    "history.over_time": ("Theo thời gian", "Over time"),
    "history.per_cycle": ("Theo chu kỳ", "Per cycle"),
    "history.loop": ("Lặp ở step {step}, {n} lần", "Loop at step {step}, {n} passes"),
    "history.cycle_out": ("Ah xả mỗi chu kỳ", "Ah out per cycle"),
    "history.cycle_in": ("Ah sạc mỗi chu kỳ", "Ah in per cycle"),
    "history.cycle_values": ("xả {out:.3f}  sạc {into:.3f} Ah", "out {out:.3f}  in {into:.3f} Ah"),
    "history.no_loop": (
        "Quy trình không có vòng lặp nên không chia theo chu kỳ được.",
        "The program has no loop, so there are no cycles to show.",
    ),
    "history.no_cycle": ("Chưa có chu kỳ nào chạy trọn.", "No cycle has been completed yet."),
    "history.compare": ("So sánh {n} lần chạy", "Comparing {n} runs"),
    "history.compare.most": (
        "Chỉ hiện {n} lần chạy đầu tiên trong số đã chọn.",
        "Only the first {n} of the selected runs are shown.",
    ),
    "history.delete.tip": (
        "Xóa hẳn các lần chạy đã chọn (Delete)",
        "Delete the selected runs for good (Delete)",
    ),
    "history.delete.ask": (
        "Xóa hẳn {n} lần chạy và toàn bộ dữ liệu của nó?\n{names}\n\nKhông khôi phục lại được.",
        "Delete {n} run(s) and all their data?\n{names}\n\nThis cannot be undone.",
    ),
    "history.delete.resumable": (
        "⚠ {n} bài bị ngắt trong số này còn chạy tiếp được.",
        "⚠ {n} of them were interrupted and could still be resumed.",
    ),
    "history.delete.running": (
        "{n} bài đang chạy sẽ được giữ lại.",
        "{n} still running will be kept.",
    ),
    "history.deleting": ("Đang xóa…", "Deleting…"),
    "history.deleted": (
        "Lần chạy này đã bị xóa khỏi Lịch sử.",
        "This run was deleted from the history.",
    ),
    "program.draft_kept": (
        "Quy trình soạn dở lần trước chưa lưu; nó vẫn còn ở trang Quy trình.",
        "The program you had not saved last time is still on the Programs page.",
    ),
    "history.search": ("Tìm theo tên, quy trình, máy", "Search name, program, tester"),
    "history.any_state": ("Mọi kết quả", "Any result"),
    "history.count": ("{shown}/{all} lần chạy", "{shown} of {all} runs"),
    "history.charged": ("Ah sạc", "Ah in"),
    "history.discharged": ("Ah xả", "Ah out"),
    "history.ah.tip": (
        "Tổng cộng của mọi step trong cả lần chạy",
        "Total of all steps over the whole run",
    ),
    "history.started": ("Bắt đầu", "Started"),
    "history.state": ("Kết quả", "Result"),
    "run_state.running": ("Đang chạy", "Running"),
    "run_state.finished": ("Hoàn tất", "Finished"),
    "run_state.stopped_by_user": ("Đã dừng", "Stopped"),
    "run_state.error": ("Lỗi", "Fault"),
    "run_state.interrupted": ("Bị ngắt", "Interrupted"),
    "col.step": ("Step", "Step"),
    "col.cycle": ("Chu kỳ", "Cycle"),
    "col.reason": ("Kết thúc do", "Ended by"),
    "col.end_v": ("Áp cuối (V)", "End voltage (V)"),
    "reason.cutoff": ("tới ngưỡng ngắt", "cutoff reached"),
    "reason.condition": ("đạt điều kiện", "condition met"),
    "reason.rest_done": ("hết giờ nghỉ", "rest finished"),
    "reason.already_at_cutoff": ("đã ở ngưỡng ngắt", "already at cutoff"),
    "reason.skipped": ("bỏ qua", "skipped"),
    # Settings
    "settings.language": ("Ngôn ngữ", "Language"),
    "settings.dark": ("Nền tối", "Dark theme"),
    "settings.sound": (
        "Âm báo khi kênh chạy xong hoặc lỗi",
        "Sound when a channel finishes or has a fault",
    ),
    "settings.testers": ("Máy", "Testers"),
    "settings.cells": ("Loại pin", "Cell types"),
    "settings.look": ("Hiển thị", "Appearance"),
    "settings.remove_tester.ask": (
        "Gỡ {name}? Các kênh đang chạy trên máy này sẽ dừng.",
        "Remove {name}? Channels running on it will be stopped.",
    ),
    "tester.port": ("Cổng", "Port"),
    "tester.name_taken": ("Đã có máy tên này.", "There already is a tester with this name."),
    "tester.port_taken": ("Cổng này đã được dùng.", "This port is already in use."),
    "tester.no_ports": ("Không thấy cổng COM nào.", "No COM ports found."),
    "tester.warning": (
        "Khi kết nối, kênh nào đang chạy mà không do phần mềm này bật sẽ bị dừng."
        " Hãy đóng ebx.exe trước.",
        "On connecting, any channel running that this app did not start will be stopped."
        " Close ebx.exe first.",
    ),
    "cell.title": ("Loại pin", "Cell type"),
    "cell.capacity": ("Dung lượng", "Capacity"),
    "cell.charge_v": ("Áp sạc đầy", "Full charge voltage"),
    "cell.discharge_v": ("Áp xả cạn", "Discharge cutoff"),
    "cell.cutoff_a": ("Imin: dòng ngắt sạc", "Imin: charge cutoff"),
    "cell.protection": ("Ngưỡng bảo vệ (quá là báo lỗi và dừng)", "Protection (beyond it: fault)"),
    "cell.max_v": ("Vmax", "Vmax"),
    "cell.min_v": ("Vmin", "Vmin"),
    "cell.max_charge_a": ("Imax sạc", "Imax charge"),
    "cell.max_discharge_a": ("Imax xả", "Imax discharge"),
    "cell.add": ("Thêm loại pin…", "Add cell type…"),
    "cell.from": ("Lấy số từ", "Start from"),
    "cell.from_nothing": ("– Tự nhập hết –", "– Enter everything –"),
    "cell.name_hint": ("Ví dụ: Samsung 35E", "For example: Samsung 35E"),
    "cell.name_needed": ("Hãy đặt tên cho loại pin.", "Give the cell type a name."),
    "cell.zero": (
        "Dung lượng và các dòng phải lớn hơn 0.",
        "Capacity and currents must be above 0.",
    ),
    "cell.cutoff_high": (
        "Dòng ngắt sạc phải nhỏ hơn Imax sạc.",
        "The charge cutoff must be below the charge Imax.",
    ),
    "cell.bad_voltages": (
        "Các áp phải theo thứ tự: Vmin ≤ xả cạn < sạc đầy ≤ Vmax.",
        "The voltages must be in order: Vmin ≤ discharge cutoff < full charge ≤ Vmax.",
    ),
    "cell.name_taken": ("Đã có loại pin tên này.", "There already is a cell type with this name."),
    "cell.delete.ask": ("Xóa loại pin “{name}”?", "Delete the cell type “{name}”?"),
    "orphan": (
        "{place} đang chạy mà không do phần mềm này bật, đã dừng.",
        "{place} was running without this app having started it; it was stopped.",
    ),
    "interrupted.no_tester": (
        "Máy này không còn trong danh sách. Thêm lại máy cùng tên để khôi phục.",
        "This tester is no longer listed. Add one with the same name to restore the run.",
    ),
    # Closing and storage
    "quit.title": ("Tắt EBX Studio?", "Close EBX Studio?"),
    "quit.ask": (
        "{n} kênh đang chạy sẽ dừng và không chạy tiếp được.",
        "{n} running channel(s) will be stopped and cannot be resumed.",
    ),
    "quit.now": ("Dừng và tắt", "Stop and close"),
    "quit.stopping": (
        "Đang dừng máy và lưu dữ liệu…",
        "Stopping the testers and saving…",
    ),
    "quit.not_off": (
        "Chưa xác nhận được dòng đã tắt ở: {names}.\nHãy nhìn đèn vàng trên máy;"
        " nếu còn sáng sau 1 phút, tháo cell hoặc ngắt nguồn máy.",
        "Could not confirm that the output is off on: {names}.\nCheck the yellow lights;"
        " if one is still on after a minute, remove the cell or cut the tester's power.",
    ),
    "quit.not_saved": (
        "Một phần dữ liệu cuối không lưu được. Kiểm tra dung lượng ổ đĩa.",
        "Some of the latest data could not be saved. Check the disk space.",
    ),
    "storage.error": (
        "Không ghi được dữ liệu, đang thử lại: {error}",
        "Cannot save data, retrying: {error}",
    ),
    # Changing a run during a pause
    "edit_steps": ("Sửa step…", "Edit steps…"),
    "tip.edit_steps": (
        "Thêm, xóa, sửa step của bài đang tạm dừng, hoặc chọn step để chạy tiếp",
        "Add, remove or change steps of the paused run, or choose where it goes on",
    ),
    "run_edit.title": ("Sửa bài đang tạm dừng", "Edit the paused run"),
    "run_edit.help": (
        "Chỉ đổi bài đang chạy trên kênh này. Quy trình đã lưu vẫn giữ nguyên.",
        "This only changes the run on this channel. The saved program stays as it is.",
    ),
    "run_edit.kind": ("Loại step", "Step type"),
    "run_edit.resume_at": ("Chạy tiếp từ", "Resume at"),
    "run_edit.here": ("Chạy tiếp từ step này", "Resume at this step"),
    "run_edit.apply": ("Áp dụng, vẫn tạm dừng", "Apply, stay paused"),
    "tip.run_edit.apply": (
        "Đổi step nhưng chưa có dòng chạy cho tới khi bấm Chạy tiếp",
        "Changes the steps; nothing flows until you press Resume",
    ),
    "run_edit.resume": ("Áp dụng và chạy tiếp", "Apply and resume"),
    "run_edit.goes_on": (
        "Step đang dở: thời gian và Ah được đếm tiếp từ chỗ đã chạy.",
        "The step it was in: its time and Ah go on from where they were.",
    ),
    "run_edit.starts": (
        "Step này bắt đầu từ đầu, thời gian và Ah đếm từ 0."
        " Phần đã chạy của step cũ được lưu riêng.",
        "This step starts from its beginning, with time and Ah at 0."
        " What the old step did is kept as a result of its own.",
    ),
    "run_edit.not_a_loop": (
        "Hãy chọn step để chạy tiếp; không chạy tiếp từ step Lặp được.",
        "Choose the step to resume at; it cannot be a Loop.",
    ),
    "run_edit.next": ("Sẽ chạy tiếp từ step {n}", "Will resume at step {n}"),
    "reason.changed": ("sửa lúc tạm dừng", "edited in a pause"),
    # The live view, a window of its own
    "live.title": ("Theo dõi trực tiếp", "Live view"),
    "live.latest": ("Tự theo bài mới nhất", "Follow the latest test"),
    "live.none": (
        "Chưa có bài test nào trong thư mục này:\n{folder}",
        "No test has been saved in this folder yet:\n{folder}",
    ),
    "live.unread": ("Không đọc được dữ liệu, đang thử lại: {error}", "Cannot read: {error}"),
    "live.stale": (
        "⚠ Không có số đo mới từ {time} trước. App chạy test có thể đã tắt hoặc bị treo.",
        "⚠ No new reading for {time}. The app running the test may be closed or stuck.",
    ),
    "live.last": ("Số đo cuối lúc {time}", "Last reading at {time}"),
    "level.counted": (
        "Mức pin: ước tính từ Ah đếm được kể từ lần đầy hoặc cạn gần nhất.",
        "Level: estimated from the Ah counted since the cell was last full or empty.",
    ),
    "level.from_start": (
        "Chưa biết lúc bắt đầu cell còn bao nhiêu, nên mức này chỉ là Ah đã nạp hoặc xả"
        " trong bài test.",
        "The charge at the start is not known, so this level only shows the Ah moved"
        " during the test.",
    ),
    "already_running": (
        "EBX Studio đang chạy rồi.",
        "EBX Studio is already running.",
    ),
}


class Texts:
    def __init__(self, language: str) -> None:
        self.language = language
        self._column = list(LANGUAGES).index(language)

    def __call__(self, key: str, **values: object) -> str:
        text = _TEXT[key][self._column]
        return text.format(**values) if values else text
