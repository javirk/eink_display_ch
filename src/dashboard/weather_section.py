import os
import time
import datetime
from http.client import HTTPException
from PIL import Image, ImageDraw
import json
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import urlopen

from src.dashboard.core import Section, ServiceUnavailableError

# From https://open-meteo.com//en/docs
WEATHER_CODES = {
	"0": "sunny.png",
	"1": "mostlysunny.png",
	"2": "partlycloudy.png",
	"3": "cloudy.png",
	"45": "fog.png",
	"48": "fog.png",
	"51": "chancerain.png",
	"53": "chancerain.png",
	"55": "rain.png",
	"56": "chancesleet.png",
	"57": "sleet.png",
	"61": "chancerain.png",
	"63": "rain.png",
	"65": "rain.png",
	"66": "chancesleet.png",
	"67": "sleet.png",
	"71": "chancesnow.png",
	"73": "snow.png",
	"75": "snow.png",
	"77": "flurries.png",
	"80": "chancerain.png",
	"81": "rain.png",
	"82": "rain.png",
	"85": "chancesnow.png",
	"86": "snow.png",
	"95": "tstorms.png",
	"96": "chancetstorms.png",
	"97": "tstorms.png",
	"99": "tstorms.png"
}

class WeatherSection(Section):
    default_retry_interval = datetime.timedelta(minutes=2)

    def __init__(self, subsections, refresh_interval, city):
        '''
        It will show multiple parameters, but retrieve them only once.
        Use subsections with different positions and sizes for them
        place: Latitude and longitude
        '''
        super().__init__(subsections, refresh_interval)
        self.city = city
        self.last_prediction_time = None
        self.last_attempt_time = None
        self.available = True
        self.retry_interval = (
            min(refresh_interval, self.default_retry_interval)
            if refresh_interval is not None
            else self.default_retry_interval
        )
        self.location = None
        self.data = {}

    def get_json(self, url, params):
        try:
            with urlopen(f"{url}?{urlencode(params)}", timeout=10) as response:
                return json.load(response)
        except (URLError, TimeoutError, OSError, HTTPException, json.JSONDecodeError) as exc:
            raise ServiceUnavailableError(f"Weather service request failed: {exc}") from exc

    def get_city_location(self):
        payload = self.get_json(
            "https://geocoding-api.open-meteo.com/v1/search",
            {"name": self.city, "countryCode": "CH", "count": 1},
        )
        locations = payload.get("results") if isinstance(payload, dict) else None

        if not locations:
            raise ServiceUnavailableError(f"City not found: {self.city}")
        return locations[0]

    def current_weather(self):
        if self.location is None:
            self.location = self.get_city_location()

        data = self.get_json(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": self.location["latitude"],
                "longitude": self.location["longitude"],
                "current": "temperature_2m,weather_code,is_day,precipitation",
                "daily": "temperature_2m_max,temperature_2m_min",
                "timezone": "Europe/Zurich",
                "forecast_days": 1,
            },
        )
        if not isinstance(data, dict) or "current" not in data:
            raise ServiceUnavailableError("Unexpected response from weather service")
        return data

    def init_section(self):
        self.update_data()

    def needs_refresh(self):
        if self.last_attempt_time is None:
            return True
        interval = self.refresh_interval if self.available else self.retry_interval
        return time.monotonic() - self.last_attempt_time >= interval.total_seconds()

    def update_data(self):
        self.last_attempt_time = time.monotonic()
        try:
            raw_data = self.current_weather()
            updated_data = {}
            for name in self.subsections: # Iterate names only
                if '/' in name:
                    name_1, name_2 = name.split('/')
                    d = raw_data[name_1][name_2]
                    if isinstance(d, list):
                        d = d[0]
                    new_data = str(d)
                else:
                    new_data = str(raw_data[name])

                if self.subsections[name]['type'] == 'icon':
                    new_data = self.transform_weather_code(new_data, raw_data["current"]["is_day"])
                    new_data = os.path.join('assets', 'weather_icons', new_data)
                updated_data[name] = new_data
        except ServiceUnavailableError:
            self.available = False
            raise
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            self.available = False
            raise ServiceUnavailableError(f"Invalid weather data: {exc}") from exc

        self.data = updated_data
        self.last_prediction_time = datetime.datetime.now()
        self.available = True

    @staticmethod
    def transform_weather_code(code, is_day):
        file = WEATHER_CODES.get(code, "unknown.png")
        file = 'nt_' + file if not is_day else file
        return file

    def draw(self, framebuffer):
        if self.debug:
            print("Drawing Weather")
        # framebuffer is not a buffer, actually
        # ImageDraw.Draw modifies in place.
        draw = ImageDraw.Draw(framebuffer)
        regions = []
        for name, subsection in self.subsections.items():
            position = subsection['position']

            if subsection['type'] == 'icon':
                size = subsection['size']
                regions.append((position[0], position[1], position[0] + size[0], position[1] + size[1]))
                icon_path = self.data.get(name)
                if icon_path is None or not os.path.isfile(icon_path):
                    continue
                # Put the corresponding icon in self.data
                icon = Image.open(icon_path)
                if icon.mode in ("RGBA", "LA") or "transparency" in icon.info:
                    rgba = icon.convert("RGBA")
                    white_bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
                    icon = Image.alpha_composite(white_bg, rgba).convert("L")
                else:
                    icon = icon.convert("L")
                icon = icon.resize(size)
                mask = Image.eval(icon, lambda pixel: 255 - pixel)
                framebuffer.paste(0, position, mask)

            else:
                text = self.data.get(name, "--")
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
