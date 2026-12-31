import os
from datetime import datetime, time as dt_time
from PIL import Image, ImageFont, ImageDraw


class ServiceUnavailableError(Exception):
    """Raised when an external service cannot be reached or returns invalid data."""


class Section:
    def __init__(self, subsections, refresh_interval):
        self.subsections = subsections
        self.refresh_interval = refresh_interval
        self.debug = False
        self.region = None

    def init_section(self):
        pass

    def needs_refresh(self):
        pass

    def update_data(self):
        pass

    def render(self):
        pass

    def draw(self, framebuffer):
        pass



class Dashboard:
    def __init__(
        self,
        handler,
        fonts: dict,
        background=None,
        debug=False,
        sleep_start: dt_time | None = None,
        sleep_end: dt_time | None = None,
    ):
        '''
        debug (bool): Just save the frame
        '''
        self.handler = handler
        # main.py supplies Pillow font objects, already loaded from their files.
        self.fonts = fonts
        self.sections: list[Section] = []
        self.max_partial_refreshes = 10
        self.partial_refresh_count = 0
        self.background = None
        self.framebuffer = None
        self.init_framebuffer(background)
        self.debug = debug
        self.sleep_start = sleep_start
        self.sleep_end = sleep_end
        self.is_sleeping = False
        self._initialized = False

    def load_fonts(self, path, names_sizes: dict):
        fonts = {}
        assert len(names_sizes) > 0, 'At least one font must be specified'
        for name, size in names_sizes.items():
            if not isinstance(size, (int, float)):
                fonts[name] = size
                continue
            font_path = os.path.join(path, name)
            if os.path.isfile(font_path):
                fonts[name] = ImageFont.truetype(font_path, size)
        return fonts

    def init_framebuffer(self, background):
        if background is None:
            # White background
            background = Image.new('1', (self.handler.width, self.handler.height), 255)
        self.background = background.convert('1', dither=Image.Dither.NONE)
        self.framebuffer = self.background.copy()

    def add_section(self, section_type, **kwargs):
        section = section_type(**kwargs)
        section.debug = self.debug
        self.sections.append(section)

    def refresh(self):
        pass

    def draw_all_sections(self):
        self.framebuffer = self.background.copy()
        for section in self.sections:
            section.region = None
            section.draw(self.framebuffer)
        
        self.full_refresh() 

    def is_sleep_time(self, now: datetime | None = None) -> bool:
        if self.sleep_start is None or self.sleep_end is None:
            return False
        if self.sleep_start == self.sleep_end:
            return False

        current_time = (now or datetime.now()).time()
        if self.sleep_start < self.sleep_end:
            return self.sleep_start <= current_time < self.sleep_end
        return current_time >= self.sleep_start or current_time < self.sleep_end

    def enter_sleep(self):
        if self.is_sleeping:
            return
        print("Entering sleep mode")
        self.clear()
        self.partial_refresh_count = 0
        self.is_sleeping = True

    def wake_up(self, now: datetime | None = None, stop_event=None):
        print("Waking up from sleep mode")
        self.partial_refresh_count = 0
        if not self._initialized:
            self.init_all(now=now, stop_event=stop_event)
            return

        self.framebuffer = self.background.copy()
        for section in self.sections:
            if stop_event is not None and stop_event.is_set():
                return
            section.region = None
            try:
                section.update_data()
            except ServiceUnavailableError as exc:
                print(
                    f"Service unavailable during wake up ({section.__class__.__name__}): {exc}"
                )
            section.draw(self.framebuffer)

        if stop_event is not None and stop_event.is_set():
            return

        self.full_refresh()
        self.is_sleeping = False

    def init_all(self, now: datetime | None = None, stop_event=None):
        if stop_event is not None and stop_event.is_set():
            return
        if self.is_sleep_time(now):
            self.enter_sleep()
            return

        self.framebuffer = self.background.copy()
        for section in self.sections:
            if stop_event is not None and stop_event.is_set():
                return
            section.region = None
            try:
                section.init_section()
            except ServiceUnavailableError as exc:
                print(
                    f"Service unavailable during init ({section.__class__.__name__}): {exc}"
                )
            section.draw(self.framebuffer)

        if stop_event is not None and stop_event.is_set():
            return

        self._initialized = True
        self.is_sleeping = False
        self.partial_refresh_count = 0
        self.full_refresh()

    def update(self, now: datetime | None = None, stop_event=None):
        if stop_event is not None and stop_event.is_set():
            return
        if self.is_sleep_time(now):
            self.enter_sleep()
            return

        if self.is_sleeping:
            self.wake_up(now=now, stop_event=stop_event)
            return

        changed_regions = []

        for section in self.sections:
            if stop_event is not None and stop_event.is_set():
                return
            if section.needs_refresh():
                previous_region = section.region
                if previous_region is not None:
                    self.restore_background(previous_region)

                try:
                    section.update_data()
                except ServiceUnavailableError as exc:
                    print(
                        f"Service unavailable during update ({section.__class__.__name__}): {exc}"
                    )
                section.region = None
                section.draw(self.framebuffer)

                if previous_region is not None and section.region is not None:
                    changed_regions.append(self.union_regions(previous_region, section.region))
                elif previous_region is not None:
                    changed_regions.append(previous_region)
                elif section.region is not None:
                    changed_regions.append(section.region)
                else:
                    # A section without measurable bounds cannot be sent as a
                    # partial update. Its changes are already in the framebuffer.
                    if stop_event is not None and stop_event.is_set():
                        return
                    self.full_refresh()
                    self.partial_refresh_count = 0
                    return

        if not changed_regions or (stop_event is not None and stop_event.is_set()):
            return

        if self.partial_refresh_count >= self.max_partial_refreshes:
            self.full_refresh()
            self.partial_refresh_count = 0
            return

        self.partial_update(changed_regions)
        self.partial_refresh_count += 1

    def restore_background(self, region):
        x0, y0, x1, y1 = region
        bounds = (max(0, x0), max(0, y0), min(self.framebuffer.width, x1), min(self.framebuffer.height, y1))
        if bounds[0] >= bounds[2] or bounds[1] >= bounds[3]:
            return
        self.framebuffer.paste(self.background.crop(bounds), bounds[:2])

    @staticmethod
    def union_regions(first, second):
        return (
            min(first[0], second[0]),
            min(first[1], second[1]),
            max(first[2], second[2]),
            max(first[3], second[3]),
        )

    def get_region_buffer(self, region):
        x0, y0, x1, y1 = region

        # Align horizontal boundaries to byte boundaries
        x0 = (x0 // 8) * 8
        x1 = ((x1 + 7) // 8) * 8

        crop = self.framebuffer.crop((x0, y0, x1, y1)).convert(
            "1", dither=Image.Dither.NONE
        )

        # Pack only the cropped region.
        # Check byte polarity against your driver.
        return crop, (x0, y0, x1, y1)

    def partial_update(self, regions):
        if self.debug:
            self.save_buffer()
            return

        # Combine regions into one bounding rectangle
        x0 = min(r[0] for r in regions)
        y0 = min(r[1] for r in regions)
        x1 = max(r[2] for r in regions)
        y1 = max(r[3] for r in regions)

        patch, (x0, y0, x1, y1) = self.get_region_buffer((x0, y0, x1, y1))
        with self.handler.display_bilevel_partial_refresh() as display_patch:
            display_patch(patch, xy=(x0, y0))

    def full_refresh(self):
        if not self.debug:
            with self.handler.display_bilevel_full_refresh() as display:
                display(self.framebuffer)
        else:
            self.save_buffer()

    def clear(self):
        if not self.debug:
            self.handler.clear()
            self.handler.sleep()
        else:
            self.framebuffer = Image.new(
                '1', (self.framebuffer.width, self.framebuffer.height), 255
            )
            self.save_buffer()

    def save_buffer(self):
        self.framebuffer.save('debug.png')
