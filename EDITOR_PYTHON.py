import tkinter as tk
from tkinter import filedialog, simpledialog
import subprocess, os, sys, re, threading, queue

KEYWORDS = r'\b(False|None|True|and|as|assert|async|await|break|class|continue|def|del|elif|else|except|finally|for|from|global|if|import|in|is|lambda|nonlocal|not|or|pass|raise|return|try|while|with|yield)\b'

THEME = {
    "bg": "#1e1e2e", "fg": "#cdd6f4", "sel": "#313244", "tab": "#181825",
    "accent": "#89b4fa", "kw": "#cba6f7", "str": "#a6e3a1",
    "cmt": "#6c7086", "num": "#fab387"
}

# -------- EDITOR -------- #
class Editor(tk.Text):
    def __init__(self, master):
        super().__init__(master,
            bg=THEME["bg"], fg=THEME["fg"],
            insertbackground=THEME["fg"],
            selectbackground=THEME["sel"],
            font=("Courier New", 12),
            wrap="none", undo=True)

        self.tag_config("kw", foreground=THEME["kw"])
        self.tag_config("str", foreground=THEME["str"])
        self.tag_config("cmt", foreground=THEME["cmt"])
        self.tag_config("num", foreground=THEME["num"])

        self.bind("<KeyRelease>", self.highlight)
        self.bind("<Tab>", lambda e: (self.insert("insert", "    "), "break"))

    def highlight(self, _=None):
        for tag in ("kw", "str", "cmt", "num"):
            self.tag_remove(tag, "1.0", "end")

        content = self.get("1.0", "end")

        patterns = [
            ("cmt", r'#[^\n]*'),
            ("str", r'("""[\s\S]*?"""|\'\'\'[\s\S]*?\'\'\'|"[^"\n]*"|\'[^\'\n]*\')'),
            ("num", r'\b\d+\.?\d*\b'),
            ("kw", KEYWORDS)
        ]

        for tag, pat in patterns:
            for m in re.finditer(pat, content):
                self.tag_add(tag, f"1.0+{m.start()}c", f"1.0+{m.end()}c")


# -------- APP -------- #
class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PyEdit")
        self.geometry("1100x700")
        self.configure(bg=THEME["bg"])

        self.files = {}
        self.current = None
        self.process = None
        self.stdin_write_fd = None
        self.output_queue = queue.Queue()

        self.build_ui()
        self.new_file()

    def build_ui(self):
        # Top bar
        bar = tk.Frame(self, bg=THEME["tab"])
        bar.pack(fill="x")

        for text, cmd in [
            ("New", self.new_file),
            ("Open", self.open_file),
            ("Save", self.save_file),
            ("Rename", self.rename_file),
            ("Delete", self.delete_file),
            ("Run ▶", self.run_file)
        ]:
            tk.Button(bar, text=text, command=cmd,
                      bg=THEME["accent"], fg=THEME["bg"],
                      relief="flat", padx=10).pack(side="left", padx=3, pady=2)

        self.tab_bar = tk.Frame(self, bg=THEME["tab"])
        self.tab_bar.pack(fill="x")

        # Editor
        self.editor = Editor(self)
        self.editor.pack(fill="both", expand=True)

        # Bottom terminal + input (FIXED)
        bottom = tk.Frame(self, bg="#11111b")
        bottom.pack(fill="x")

        self.terminal = tk.Text(bottom, height=8,
                                bg="#11111b", fg=THEME["str"],
                                state="disabled")
        self.terminal.pack(fill="x")

        # Input area with label
        input_frame = tk.Frame(bottom, bg="#11111b")
        input_frame.pack(fill="x", pady=3)

        tk.Label(input_frame, text="Input ▸", bg="#11111b",
                 fg=THEME["accent"], font=("Courier New", 10)).pack(side="left", padx=5)

        self.input_box = tk.Entry(input_frame,
                                  bg="#1e1e2e", fg="white",
                                  insertbackground="white")
        self.input_box.pack(fill="x", expand=True, side="left", padx=(0, 5))

        self.input_box.bind("<Return>", self.send_input)
        self.input_box.focus()

    # -------- FILE -------- #
    def new_file(self):
        name = f"untitled{len(self.files)+1}.py"
        self.files[name] = {"content": "", "path": None}
        self.current = name

        self.add_tab(name)
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", "# Start coding...\n")

    def open_file(self):
        path = filedialog.askopenfilename()
        if not path:
            return

        try:
            with open(path, encoding="utf-8") as f:
                content = f.read()
        except:
            with open(path, errors="ignore") as f:
                content = f.read()

        name = os.path.basename(path)
        self.files[name] = {"content": content, "path": path}
        self.current = name

        self.add_tab(name)
        self.load_file(name)

    def save_file(self):
        if not self.current:
            return

        content = self.editor.get("1.0", "end-1c")
        path = self.files[self.current]["path"]

        if not path:
            path = filedialog.asksaveasfilename(defaultextension=".py")
            if not path:
                return
            self.files[self.current]["path"] = path

        with open(path, "w", encoding="utf-8", errors="ignore") as f:
            f.write(content)

    def rename_file(self):
        new = simpledialog.askstring("Rename", "New name:")
        if new and new not in self.files:
            self.files[new] = self.files.pop(self.current)
            self.current = new
            self.refresh_tabs()

    def delete_file(self):
        self.files[self.current]["tab"].destroy()
        del self.files[self.current]

        if self.files:
            self.switch_file(next(iter(self.files)))
        else:
            self.new_file()

    # -------- TABS -------- #
    def add_tab(self, name):
        frame = tk.Frame(self.tab_bar, bg=THEME["tab"])

        btn = tk.Button(frame, text=name,
                        command=lambda n=name: self.switch_file(n),
                        bg=THEME["sel"], fg=THEME["fg"],
                        relief="flat")
        btn.pack(side="left")

        tk.Button(frame, text="×",
                  command=lambda n=name: self.close_file(n),
                  bg=THEME["tab"], fg=THEME["cmt"],
                  relief="flat").pack(side="left")

        frame.pack(side="left", padx=2)

        self.files[name]["tab"] = frame
        self.files[name]["btn"] = btn

        self.refresh_tabs()

    def refresh_tabs(self):
        for name, d in self.files.items():
            d["btn"].config(bg=THEME["accent"] if name == self.current else THEME["sel"])

    def switch_file(self, name):
        self.current = name
        self.load_file(name)
        self.refresh_tabs()

    def close_file(self, name):
        self.files[name]["tab"].destroy()
        del self.files[name]

        if self.files:
            self.switch_file(next(iter(self.files)))
        else:
            self.new_file()

    def load_file(self, name):
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", self.files[name]["content"])
        self.editor.highlight()

    # -------- RUN -------- #
    def run_file(self):
        self.save_file()
        path = self.files[self.current]["path"]
        if not path:
            return

        self.clear_terminal()

        def run():
            try:
                env = os.environ.copy()
                env["PYTHON_BASIC_REPL"] = "1"

                # Use os.pipe() for stdin (fixes Python 3.13+ pipe issue)
                stdin_r, stdin_w = os.pipe()
                self.stdin_write_fd = stdin_w
                self.process = subprocess.Popen(
                    [sys.executable, "-u", path],
                    stdin=stdin_r,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    bufsize=1,
                    env=env
                )
                os.close(stdin_r)

                while True:
                    char = self.process.stdout.read(1)
                    if not char:
                        break
                    self.output_queue.put(char)

                for line in self.process.stderr:
                    self.output_queue.put(line)

            except Exception as e:
                self.output_queue.put(str(e))

        threading.Thread(target=run, daemon=True).start()
        self.poll_output()

    def poll_output(self):
        while not self.output_queue.empty():
            self.write_terminal(self.output_queue.get_nowait())
        if self.process and self.process.poll() is None:
            self.after(50, self.poll_output)

    def send_input(self, event):
        if self.process and self.stdin_write_fd:
            user_input = self.input_box.get()
            try:
                os.write(self.stdin_write_fd, (user_input + "\n").encode())
                self.write_terminal(user_input + "\n")
            except:
                pass
            self.input_box.delete(0, "end")

    # -------- TERMINAL -------- #
    def write_terminal(self, text):
        self.terminal.config(state="normal")
        self.terminal.insert("end", text)
        self.terminal.see("end")
        self.terminal.config(state="disabled")

    def clear_terminal(self):
        self.terminal.config(state="normal")
        self.terminal.delete("1.0", "end")
        self.terminal.config(state="disabled")


if __name__ == "__main__":
    App().mainloop()