"""Release notes and responsive update progress; Tk stays on its own thread."""
import io
import queue
from desktop_widgets.ui import scaled as tk
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageOps, ImageTk

from desktop_widgets.theme import Theme
from desktop_widgets.ui.components import RoundedButton, centred, release_notes_view
from desktop_widgets.services import updater
from desktop_widgets.ui import motion


class UpdateScreen:
    def __init__(self, root, release, before_install=lambda: None, theme=None):
        self.root, self.release, self.before_install = root, release, before_install
        self.theme = t = theme or Theme()
        self.busy = False
        self._poll_id = None
        self.events = queue.SimpleQueue()
        picture = self._open_picture(release.get('picture'))
        k, w, h, x, y = centred(root, 720 if picture else 620, 640 if picture else 620, margin=20)
        self.win = tk.Toplevel(root, scale=k)
        self.win.title('DesktopWidget update')
        self.win.configure(bg=t.bg)
        self.win.geometry(f'{w}x{h}+{x}+{y}')
        self.win.protocol('WM_DELETE_WINDOW', self.close)
        self.win.bind('<Escape>', lambda e: self.close())
        from desktop_widgets.theme import TYPE
        self.stage = None
        if picture:
            size = tk.px(w * k), tk.px(w * k * 9 / 16)
            self._photo = ImageTk.PhotoImage(ImageOps.fit(picture, size, Image.Resampling.LANCZOS), master=self.win)
            self.stage = tk.Label(self.win, image=self._photo, bg=t.bg, bd=0)
            self.stage.pack(fill='x')
        tk.Label(self.win, text='An update is ready', font=TYPE['display'],
                 bg=t.bg, fg=t.txt).pack(anchor='w', padx=24, pady=(24, 4))
        tk.Label(self.win, text=f'Version {updater.VERSION}  →  {release["tag_name"]}',
                 font=TYPE['body'], bg=t.bg, fg=t.txt2).pack(anchor='w', padx=24)
        self.notes = release_notes_view(self.win, release.get('body') or
                                        'Improvements and fixes for DesktopWidget.', t)
        if not picture:
            tk.Label(self.win, text='What’s new', font=TYPE['strong'],
                     bg=t.bg, fg=t.txt).pack(anchor='w', padx=24, pady=(20, 8))
            self.notes.pack(fill='both', expand=True, padx=24)
        self.status = tk.Label(self.win, text=('A short tour shows what is new after the update. ' if picture else '') +
                               'Your widgets and settings will be kept. The app will restart.',
                               bg=t.bg, fg=t.txt2, font=TYPE['caption'], wraplength=w-48,
                               justify='left', anchor='w')
        self.status.pack(fill='x', padx=24, pady=(16, 8))
        self.progress = tk.Canvas(self.win, height=4, bg=t.bg, highlightthickness=0)
        self.progress.pack(fill='x', padx=24, pady=(0, 16))
        self.actions = tk.Frame(self.win, bg=t.bg)
        self.actions.pack(fill='x', padx=24, pady=(0, 24))
        self.show_actions('Download and restart')
        self.win.grab_set()
        self.win.lift()

    @staticmethod
    def _open_picture(data):
        """The release's picture, or None: without it the notes are shown."""
        if not data:
            return None
        try:
            image = Image.open(io.BytesIO(data), formats=('JPEG',))
            return image.convert('RGB') if max(image.size) <= 4000 else None
        except Exception:
            return None

    def _swap(self):
        """The picture, or every change in words."""
        if self.notes.winfo_manager():
            self.notes.place_forget()
        else:
            self.notes.place(in_=self.stage, x=0, y=0, relwidth=1, relheight=1)
            self.notes.tkraise()

    def show_actions(self, label):
        for child in self.actions.winfo_children(): child.destroy()
        RoundedButton(self.actions, 'Later', self.close, self.theme).pack(side='left')
        if self.stage:
            RoundedButton(self.actions, 'All changes', self._swap, self.theme).pack(side='left', padx=(8, 0))
        RoundedButton(self.actions, label, self.start, self.theme, accent=True).pack(side='right')

    def close(self):
        if not self.busy:
            if self._poll_id:
                self.root.after_cancel(self._poll_id)
                self._poll_id = None
            self.win.grab_release()
            motion.vanish(self.win)

    def start(self):
        if self.busy: return
        self.before_install()
        self.busy = True
        for child in self.actions.winfo_children(): child.destroy()
        self.status.configure(text='Preparing download…')
        pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='update-install')
        events = self.events      # the download thread must not hold the window (see media_widget)
        self.future = pool.submit(updater.apply_update, self.release,
                                  progress=lambda label, fraction: events.put((label, fraction)),
                                  restart=False)
        pool.shutdown(wait=False)
        self._poll_id = self.root.after(100, self.poll)

    def poll(self):
        if self._poll_id:
            self.root.after_cancel(self._poll_id)
            self._poll_id = None
        if not self.win.winfo_exists():
            return
        latest = None
        while not self.events.empty(): latest = self.events.get()
        if latest:
            label, fraction = latest
            self.status.configure(text=label + (f' · {fraction:.0%}' if fraction is not None else '…'))
            self.progress.delete('all')
            width = self.progress.winfo_width()
            self.progress.create_line(2, 2, width - 2, 2, width=1, fill=self.theme.txt2)
            done = max(4, (width - 4) * (fraction if fraction is not None else 0.12))
            self.progress.create_line(2, 2, done, 2, width=4, capstyle='round', fill=self.theme.accent)
        if not self.future.done():
            self._poll_id = self.root.after(100, self.poll)
            return
        try:
            restart = self.future.result()
            if not callable(restart):
                raise RuntimeError('Check your connection and available disk space, then try again.')
            restart()  # Restart and exit on the main thread, after the worker has finished.
        except Exception as exc:
            self.busy = False
            self.status.configure(text=f'Update could not finish. {exc}')
            self.show_actions('Try again')
