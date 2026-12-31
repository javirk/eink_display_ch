import time
from PIL import Image, ImageDraw
from src.dashboard.core import Section

class TimeSection(Section):
    def __init__(self, subsections):
        super().__init__(subsections, refresh_interval=None)
        self.data = {}
        self.init_section()

    def init_section(self):
        self.update_data()
        return self.data

    def update_data(self):
        self.data = {
            name: time.strftime(subsection['format'])
            for name, subsection in self.subsections.items()
        }

    # draw = ImageDraw.Draw(Himage_padded)
    # num = 0
    # while (True):
    #     draw.rectangle((10, 120, 130, 170), fill=255)
    #     draw.text((10, 120), time.strftime('%H:%M:%S'), font=font24, fill=0)
    #     epd.display_Partial(epd.getbuffer(Himage_padded), 0, 0, epd.width, epd.height)

    def needs_refresh(self):
        for name, subsection in self.subsections.items():
            time_now = time.strftime(subsection['format'])
            if self.data.get(name) != time_now:
                print("Updating time")
                return True
        return False

    def draw(self, framebuffer):
        # framebuffer is not a buffer, actually
        # ImageDraw.Draw modifies in place.
        draw = ImageDraw.Draw(framebuffer)
        regions = []
        for name, subsection in self.subsections.items():
            position = subsection['position']
            text = self.data[name]
            font = subsection['font']
            anchor = subsection.get('anchor')
            bbox = draw.textbbox(position, text, font=font, anchor=anchor)
            regions.append(bbox)

            if self.debug:
                draw.rectangle(bbox, outline=128)

            draw.text(
                position,
                text,
                font=font,
                fill=subsection['text_color'],
                anchor=anchor,
            )

        if regions:
            self.region = (
                min(box[0] for box in regions),
                min(box[1] for box in regions),
                max(box[2] for box in regions),
                max(box[3] for box in regions),
            )
