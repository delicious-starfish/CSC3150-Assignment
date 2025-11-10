#!/usr/bin/env python3
import argparse
import os
import sys
import time
import tty
import termios
import select
import threading
import tkinter as tk
from tkinter import ttk, scrolledtext
import math

from typing import Tuple, List

# --- 原始代码的类和常量 ---

status_str = ["UNUSED", "EMBRYO", "SLEEPING", "RUNNABLE", "RUNNING", "ZOMBIE"]
class Process:
    def __init__(self, pid:int, priority:int, status:int):
        self.pid = pid
        self.priority = priority
        # 使用修正后的状态字符串列表来防止状态索引错误
        self.status_index = status
        self.status = status_str[status] if status < len(status_str) else f"UNKNOWN({status})"
        self.alive = True
    
    def to_str(self):
        return f"Pid {self.pid}, Priority {self.priority}, status {self.status}"

def open_pty(path: str):
    # fd是系统与IO对接的钥匙
    # 这里需要保证我们通过该fd能够读写这个pty文件，并且设置为终端的非阻塞模式
    fd = os.open(path, os.O_RDWR | os.O_NONBLOCK)
    #关闭常见的智能处理(ctrl-c, 缓冲器等)
    tty.setraw(fd)
    return fd

# --- 后端/PTY 读取逻辑 (在单独的线程中运行) ---

class PTYMonitorThread(threading.Thread):
    def __init__(self, pty_path, process_list_ref, lock):
        super().__init__()
        self.pty_path = pty_path
        self.process_list_ref = process_list_ref # 引用共享的进程列表
        self.lock = lock # 共享锁
        self.running = True
        self.fd = None
        self.write_lock = threading.Lock()
        self.ready_event = threading.Event()

    def run(self):
        if not os.path.exists(self.pty_path):
            print(f"PTY not found: {self.pty_path}")
            return

        try:
            fd = open_pty(self.pty_path)
        except Exception as e:
            print(f"Error opening PTY: {e}")
            return
        with self.write_lock:
            self.fd = fd
        self.ready_event.set()
            
        buf = bytearray()
        trigger_reporter = b"&&reporter\n"
        os.write(fd, trigger_reporter)
        trigger_test = b"&&Q3_test_silent\n"
        
        # 启动测试代码
        os.write(fd, trigger_test)
        pid_list_pre = []
        
        while self.running:
            try:
                rlist, _, _ = select.select([fd], [], [], 0.2)
                if fd in rlist:
                    try:
                        data = os.read(fd, 4096)
                    except BlockingIOError:
                        data = b"" 
                    if not data:
                        continue
                        
                    buf.extend(data)
                    # 处理报文
                    # 提取第一段报文
                    nl = buf.find(b"\n")
                    if nl == -1:
                        continue # 没有完整的行，等待更多数据
                        
                    line = buf[:nl + 1]
                    del buf[:nl + 1]

                    # 删掉多余且完整的报文（只保留最后一个完整的报文）
                    # 你的原始逻辑似乎是在一次读取中只处理最后一个完整的报文
                    while True:
                        nl = buf.find(b"\n")
                        if nl == -1:
                            break
                        line = buf[:nl + 1] # 更新 line 为最新的完整行
                        del buf[:nl + 1]
                        
                    if len(line) == 0:
                        continue
                        
                    line = line.decode('utf-8').strip()
                    # if not ('0' <= line[0] and line[0] <= '9'):
                    print(f"Get line {line}")
                    if line[0] == '&':
                        continue
                    line = line.replace("$", "")
                    line = line.strip()
                    process_report_ls = line.split(";")
                    
                    pid_list_current_report = []
                    
                    # 锁定共享数据结构进行更新
                    with self.lock:
                        for process_report in process_report_ls:
                            if len(process_report) == 0 or process_report == "\n":
                                continue
                            
                            try:
                                # 假设报告格式是 "PID PRIORITY STATUS"
                                pid, priority, status_idx = [int(_) for _ in process_report.split(" ")]
                                pid_list_current_report.append(pid)
                                
                                # 检查进程是否存在于共享列表中
                                if pid <= len(self.process_list_ref):
                                    # 现有进程
                                    process = self.process_list_ref[pid-1]
                                    process.priority = priority
                                    process.status_index = status_idx
                                    process.status = status_str[status_idx] if status_idx < len(status_str) else f"UNKNOWN({status_idx})"
                                    process.alive = True # 确保标记为存活
                                else:
                                    # 新进程或列表不够长
                                    new_process = Process(pid, priority, status_idx)
                                    # 填充列表直到 pid-1 索引
                                    while len(self.process_list_ref) < pid:
                                        self.process_list_ref.append(None) # 占位符
                                    self.process_list_ref[pid-1] = new_process


                            except Exception as e:
                                # print(f"Error parsing report: {process_report}. Error: {e}", file=sys.stderr)
                                pass # 忽略解析错误
                        
                        # 标记不再出现在报告中的进程为非存活
                        for i, process in enumerate(self.process_list_ref):
                            # 进程已存在且存活
                            if process and process.pid > 0 and process.alive:
                                if process.pid not in pid_list_current_report:
                                    process.alive = False
                                    # 可选：将状态设置为 UNUSED (0) 或 ZOMBIE (5)
                                    # process.status_index = 0 
                                    # process.status = status_str[0]
                        # for process in self.process_list_ref:
                        #     if process.alive:
                        #         print(process.to_str())
            except KeyboardInterrupt:
                break # 允许线程在 Ctrl+C 时退出
            except Exception as e:
                print(f"Monitor thread error: {e}", file=sys.stderr)
                time.sleep(1) # 遇到错误时暂停，避免忙循环
            
        os.close(fd) # 关闭 pty
        with self.write_lock:
            self.fd = None
        self.ready_event.clear()
        print("PTY Monitor Thread Exited.")

    def stop(self):
        self.running = False
        self.ready_event.clear()

    def send_command(self, command: str):
        if not command.endswith("\n"):
            command = command + "\n"
        encoded = command.encode("utf-8")
        for _ in range(10):
            if not self.ready_event.is_set():
                time.sleep(0.05)
                continue
            with self.write_lock:
                fd = self.fd
                if fd is None:
                    pass
                else:
                    try:
                        os.write(fd, encoded)
                        return True
                    except BlockingIOError:
                        time.sleep(0.05)
                    except OSError as e:
                        print(f"Failed to send command '{command.strip()}': {e}")
                        return False
        print(f"Monitor thread not ready to send command: {command.strip()}")
        return False


# --- Tkinter 前端 GUI ---

def get_to_surface(src:Tuple[int, int], dst:Tuple[int, int], radius:int):
    arrow:Tuple[int, int] = (dst[0] - src[0], dst[1] - src[1])
    arrow_length:float = math.sqrt(arrow[0]**2 + arrow[1]**2)
    radius_ratio:float = radius / arrow_length

    new_src:Tuple[float, float] = (src[0] + radius_ratio * arrow[0], src[1] + radius_ratio * arrow[1])
    new_dst:Tuple[float, float] = (dst[0] - radius_ratio * arrow[0], dst[1] - radius_ratio * arrow[1])

    return new_src, new_dst

class ProcessVisualizerGUI:
    def __init__(self, master:tk.Tk, pty_path):
        self.master = master
        master.title("Process State Visualizer")

        # 共享数据结构和锁
        # 进程列表 (索引为 pid - 1)
        self.process_list:List[Process] = []
        self.lock = threading.Lock()
        
        # GUI 组件
        self.canvas_width = 800
        self.canvas_height = 600
        self.canvas = tk.Canvas(master, width=self.canvas_width, height=self.canvas_height, bg="lightgray")
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        self.state_radius = 60
        self.process_radius = 10

        self.process_icon_ids:List[int] = []
        self.process_text_ids:List[int] = []
        self.process_updated:List[bool] = []
        self.priority_colors = {
            0: "red",      
            1: "orange",
            2: "yellow"
        }
        self.scheduler_paused = False
        self.pty_path = pty_path

        self.control_frame = ttk.Frame(master)
        self.control_frame.pack(fill=tk.X, padx=5, pady=5)
        self.toggle_button = ttk.Button(self.control_frame, text="Pause Scheduler", command=self.toggle_scheduler)
        self.toggle_button.pack(side=tk.LEFT)
        self.status_var = tk.StringVar(value="Scheduler: running")
        self.status_label = ttk.Label(self.control_frame, textvariable=self.status_var)
        self.status_label.pack(side=tk.LEFT, padx=10)

        #点阵
        self.state_nodes = {
            "EMBRYO":    (150, 150),
            "RUNNABLE":  (350, 150),
            "RUNNING":   (550, 150),
            "SLEEPING":  (350, 300),
            "ZOMBIE":    (350, 450),
            "UNUSED":    (150, 450)
        }

        # 绘制状态转移图
        self.draw_state_node()
        self.draw_state_transitions()

        # 启动 PTY 监控线程
        self.monitor_thread = PTYMonitorThread(pty_path, self.process_list, self.lock)
        self.monitor_thread.daemon = True # 设置为守护线程，主程序退出时它也退出
        self.monitor_thread.start()

        # 启动 GUI 刷新循环
        self.refresh_gui()
        
        # 绑定窗口关闭事件
        master.protocol("WM_DELETE_WINDOW", self.on_closing)

    def draw_state_node(self):

        for state_name, (x, y) in self.state_nodes.items():
            self.canvas.create_oval(x - self.state_radius, y - self.state_radius, 
                                    x + self.state_radius, y + self.state_radius, 
                                    outline="black", width=2, dash=(5, 2))
            self.canvas.create_text(x, y, text=state_name, font=("Arial", 10, "bold"), fill="black")
            
    def draw_state_transitions(self):
        transitions = [
            ("EMBRYO", "RUNNABLE"),
            ("RUNNABLE", "RUNNING"),
            ("RUNNABLE", "SLEEPING"),
            ("RUNNING", "RUNNABLE"),
            ("RUNNING", "SLEEPING"),
            ("RUNNING", "ZOMBIE"),
            ("SLEEPING", "RUNNABLE"),
            ("ZOMBIE", "UNUSED"),
            ("UNUSED", "EMBRYO"),
            ("SLEEPING", "RUNNING"),
            ("EMBRYO", "ZOMBIE")
        ]

        arrow_size = 8
        line_width = 1.5

        for start_state, end_state in transitions:
            start_pos = self.state_nodes.get(start_state)
            end_pos = self.state_nodes.get(end_state)
            
            if start_pos and end_pos:
                start_pos, end_pos = get_to_surface(start_pos, end_pos, self.state_radius)
                self.canvas.create_line(start_pos[0], start_pos[1], end_pos[0], end_pos[1],
                                        arrow=tk.LAST, arrowshape=(arrow_size, arrow_size, arrow_size/2),
                                        width=line_width, fill="darkblue")

    def get_process_node_offset(self, process:Process)->Tuple[int, int]:
        #统计该类内部有几个进程
        brothers = 0
        for other_process in self.process_list:
            if other_process.status_index == process.status_index:
                brothers += 1
            if other_process.pid == process.pid:
                break
        brothers -= 1
        #计算角度
        angle = brothers * 25
        offset_x = self.state_radius * 0.8 * math.sin(math.radians(angle))
        offset_y = self.state_radius * 0.8 * math.cos(math.radians(angle)) * -1

        return offset_x, offset_y


    def refresh_gui(self):
        
            
        # 锁定并读取共享数据
        with self.lock:
            # print(f"即将更新{len(self.process_list)}个进程")
            for process in self.process_list:
                if process and process.alive:
                    #得到这个图标的位置
                    base_x, base_y = self.state_nodes.get(process.status)
                    offset_x, offset_y = self.get_process_node_offset(process)
                    xx = base_x + offset_x
                    yy = base_y + offset_y
                    while process.pid > len(self.process_icon_ids):
                        self.process_icon_ids.append(-1)
                        self.process_text_ids.append(-1)
                        self.process_updated.append(False)
                    if self.process_icon_ids[process.pid - 1] == -1:
                        #建立新的图标
                        self.process_icon_ids[process.pid - 1] = self.canvas.create_oval(
                            xx - self.process_radius, yy - self.process_radius, xx + self.process_radius, yy + self.process_radius,
                            fill=self.priority_colors[process.priority], outline="black", width=1.5
                        )
                        self.process_text_ids[process.pid - 1] = self.canvas.create_text(
                            xx, yy, text=str(process.pid), fill="white", font=("Arial", 9, "bold")
                        )
                        self.process_updated[process.pid - 1] = True
                    else:
                        self.process_updated[process.pid - 1] = True
                        self.canvas.coords(self.process_icon_ids[process.pid - 1], 
                                           xx - self.process_radius, yy - self.process_radius, xx + self.process_radius, yy + self.process_radius)
                        # 移动文本
                        self.canvas.coords(self.process_text_ids[process.pid - 1], xx, yy)
                        # 更新颜色
                        self.canvas.itemconfig(self.process_icon_ids[process.pid - 1], fill=self.priority_colors[process.priority])
        #删除那些不再出现的点
        for i, updated in enumerate(self.process_updated):
            if not updated and self.process_icon_ids[i] != -1:
                self.canvas.delete(self.process_icon_ids[i])
                self.canvas.delete(self.process_text_ids[i])

                self.process_icon_ids[i] = -1
                self.process_text_ids[i] = -1
            self.process_updated[i] = False
        
        self.master.after(200, self.refresh_gui) # 刷新频率更快一些，200ms
                        


    def on_closing(self):
        """窗口关闭时停止监控线程并退出"""
        print("Closing GUI...")
        self.monitor_thread.stop()
        self.master.destroy()

    def toggle_scheduler(self):
        if self.scheduler_paused:
            sent = self.monitor_thread.send_command("&&resume_sched")
            if sent:
                self.scheduler_paused = False
                self.toggle_button.config(text="Pause Scheduler")
                self.status_var.set("Scheduler: running")
            else:
                print("Failed to send resume command.")
        else:
            sent = self.monitor_thread.send_command("&&pause_sched")
            if sent:
                self.scheduler_paused = True
                self.toggle_button.config(text="Resume Scheduler")
                self.status_var.set("Scheduler: paused")
            else:
                print("Failed to send pause command.")


def start_gui():
    """主函数用于解析参数并启动 GUI"""
    # 重新解析参数，仅用于获取 pty 路径
    parser = argparse.ArgumentParser(description="Talk to xv6 over QEMU PTY serial")
    parser.add_argument("pty", help="PTY device path, e.g. /dev/pts/5")
    parser.add_argument("--hello", action="store_true", help="Send 'Hello from ubuntu' repeatedly every 1s")
    args = parser.parse_args()
    
    # 启动 Tkinter
    root = tk.Tk()
    gui = ProcessVisualizerGUI(root, args.pty)
    root.mainloop()

if __name__ == "__main__":

    status_str = ["UNUSED", "EMBRYO", "SLEEPING", "RUNNABLE", "RUNNING", "ZOMBIE"]
    
    start_gui()