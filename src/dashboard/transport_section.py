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


class TransportSection(Section):
    line_padding = 5
    default_retry_interval = datetime.timedelta(minutes=2)

    def __init__(self, subsections, refresh_interval, last_updated_margin=2):
        '''
        It will show multiple parameters, but retrieve them only once.
        Use subsections with different positions and sizes for them
        '''
        super().__init__(subsections, refresh_interval)
        self.last_prediction_time = None
        self.last_attempt_time = None
        self.available = True
        self.retry_interval = (
            min(refresh_interval, self.default_retry_interval)
            if refresh_interval is not None
            else self.default_retry_interval
        )
        self.last_updated_margin = last_updated_margin
        self.location = None
        self.data = {}

    def get_json(self, url, params):
        try:
            with urlopen(f"{url}?{urlencode(params)}", timeout=10) as response:
                return json.load(response)
        except (URLError, TimeoutError, OSError, HTTPException, json.JSONDecodeError) as exc:
            raise ServiceUnavailableError(f"Transport service request failed: {exc}") from exc

    def fill_ids(self):
        for subsection in self.subsections.values():
            if "from_id" not in subsection:
                subsection["from_id"] = self.get_station_id(subsection["from"])
            if "to_id" not in subsection:
                subsection["to_id"] = self.get_station_id(subsection["to"])

    def get_station_id(self, station):
        matches = self.get_json(
            "https://transport.opendata.ch/v1/locations",
            {"query": station, "type": "station"},
        )
        stations = matches.get("stations") if isinstance(matches, dict) else None
        station_id = stations[0].get("id") if stations else None
        if not station_id:
            raise ServiceUnavailableError(f"Station not found: {station}")
        return station_id

    def current_connections(self, subsection):
        data = self.get_json(
            "https://transport.opendata.ch/v1/connections",
            {
                "from": subsection["from_id"],
                "to": subsection["to_id"],
                "date": time.strftime(r"%Y-%m-%d"),
                "time": time.strftime("%H:%M"),
                "limit": subsection["limit_connections"] * 5,
                "minTransferTime": "5"
            },
        )
        if not isinstance(data, dict) or "connections" not in data:
            raise ServiceUnavailableError("Unexpected response from transport service")
        return data["connections"]

    def filter_connections(self, subsection, connections):
        filters = subsection.get('filter')
        if not filters:
            return connections

        filtered_connections = []
        for connection in connections: 
            matches = False
            for name, values in filters.items():
                connection_values = connection.get(name, [])
                if not isinstance(connection_values, (list, tuple, set)):
                    connection_values = [connection_values]
                if any(value in connection_values for value in values):
                    matches = True
                    break
            if matches:
                filtered_connections.append(connection)

        return filtered_connections

    @staticmethod
    def event_time(event, field):
        if not event:
            return None
        prognosis = event.get("prognosis") or {}
        return prognosis.get(field) or event.get(field)

    @classmethod
    def abbreviate_journey(cls, connection):
        """Keep only the connection times and ordered ride/walk segments."""
        departure = cls.event_time(connection.get("from"), "departure")
        arrival = cls.event_time(connection.get("to"), "arrival")
        segments = []

        for section in connection.get("sections", []):
            start = cls.event_time(section.get("departure"), "departure")
            end = cls.event_time(section.get("arrival"), "arrival")
            is_walk = section.get("journey") is None and "walk" in section
            if is_walk:
                walk_duration = (section.get("walk") or {}).get("duration")
                try:
                    walk_duration = float(walk_duration)
                except (TypeError, ValueError):
                    start_time = cls.parse_timestamp(start)
                    end_time = cls.parse_timestamp(end)
                    walk_duration = (
                        end_time - start_time
                        if start_time is not None and end_time is not None
                        else 0
                    )
                if walk_duration <= 10 * 60:
                    continue

            segments.append({
                "kind": "walk" if is_walk else "ride",
                "start": start,
                "end": end,
            })

        return {
            "departure": departure,
            "arrival": arrival,
            "segments": segments,
        }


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
            self.fill_ids()
            updated_data = {}
            for name, subsection in self.subsections.items(): # Iterate names only
                connections = self.current_connections(subsection)
                filtered = self.filter_connections(subsection, connections)
                updated_data[name] = [
                    self.abbreviate_journey(connection) for connection in filtered
                ]
        except ServiceUnavailableError:
            self.available = False
            raise
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            self.available = False
            raise ServiceUnavailableError(f"Invalid transport data: {exc}") from exc

        self.data = updated_data
        self.last_prediction_time = datetime.datetime.now()
        self.available = True

    @staticmethod
    def parse_timestamp(value):
        if not value:
            return None
        try:
            return datetime.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        except (AttributeError, TypeError, ValueError):
            return None

    @staticmethod
    def draw_dashed_line(draw, start, end, y, dash=4, gap=3):
        x = start
        while x < end:
            dash_end = min(x + dash, end)
            draw.line((x, y, dash_end, y), fill=0, width=2)
            x = dash_end + gap

    def draw_timeline(self, draw, departure_pos, arrival_pos, journey, font, row_height):
        """Draw vehicle sections solid and walking sections dashed."""
        departure = journey["departure"]
        arrival = journey["arrival"]
        departure_box = draw.textbbox(
            departure_pos, departure[11:16], font=font, anchor='lt'
        )
        arrival_box = draw.textbbox(
            arrival_pos, arrival[11:16], font=font, anchor='rt'
        )
        radius = min(4, max(2, row_height // 8))
        line_start = departure_box[2] + radius + self.line_padding
        line_end = arrival_box[0] - radius - self.line_padding
        line_y = (departure_box[1] + departure_box[3]) // 2

        segments = journey["segments"]
        if not segments:
            segments = [{"kind": "ride", "start": departure, "end": arrival}]

        durations = []
        for segment in segments:
            segment_start = self.parse_timestamp(segment["start"])
            segment_end = self.parse_timestamp(segment["end"])
            duration = (
                segment_end - segment_start
                if segment_start is not None and segment_end is not None
                else 0
            )
            durations.append(max(0, duration))

        if not all(duration > 0 for duration in durations):
            durations = [1] * len(segments)
        total_duration = sum(durations)

        cursor = line_start
        stop_positions = [line_start]
        for index, segment in enumerate(segments):
            if index == len(segments) - 1:
                segment_end_x = line_end
            else:
                segment_end_x = round(
                    cursor + (line_end - line_start) * durations[index] / total_duration
                )

            if segment["kind"] == "walk":
                self.draw_dashed_line(draw, cursor, segment_end_x, line_y)
            else:
                draw.line((cursor, line_y, segment_end_x, line_y), fill=0, width=2)

            cursor = segment_end_x
            stop_positions.append(cursor)

        for x in stop_positions:
            draw.ellipse(
                (x - radius, line_y - radius, x + radius, line_y + radius),
                fill=0,
            )

    def draw(self, framebuffer):
        if self.debug:
            print("Drawing Transport")
        # framebuffer is not a buffer, actually
        # ImageDraw.Draw modifies in place.
        draw = ImageDraw.Draw(framebuffer)
        regions = []
        for name, subsection in self.subsections.items():
            position = subsection['position']
            connections_data = self.data.get(name, [])
            font = subsection['font']
            size = subsection['size']
            anchor = subsection.get('anchor')
            # Include the whole subsection area so the partial refresh covers
            # removed connections as well as newly drawn ones.
            regions.append((position[0], position[1], position[0] + size[1], position[1] + size[0]))
            departure_text_position = position
            arrival_text_position = (position[0] + size[1], position[1])

            if self.debug:
                draw.rectangle((position[0], position[1], position[0] + size[1], position[1] + size[0]), outline=128)

            connection_count = min(subsection['limit_connections'], len(connections_data))
            if connection_count == 0:
                if not self.available:
                    center_pos = (position[0] + size[1] // 2, position[1] + size[0] // 2)
                    draw.text(center_pos, "Unavailable", font=font, fill=0, anchor='mm')
            else:
                jump_size = size[0] // connection_count

                for i in range(connection_count):
                    journey = connections_data[i]
                    departure = journey["departure"]
                    arrival = journey["arrival"]

                    departure_pos = (departure_text_position[0], departure_text_position[1] + jump_size * i)
                    arrival_pos = (arrival_text_position[0], arrival_text_position[1] + jump_size * i)
                    draw.text(
                        departure_pos, departure[11:16], font=font, fill=0, anchor='lt'
                    )
                    draw.text(
                        arrival_pos, arrival[11:16], font=font, fill=0, anchor='rt'
                    )

                    self.draw_timeline(
                        draw,
                        departure_pos,
                        arrival_pos,
                        journey,
                        font,
                        jump_size,
                    )

            label = subsection.get('label', f"{subsection['from']} → {subsection['to']}")
            draw.text(
                subsection['text_position'],
                label,
                fill=0,
                font=font,
                anchor='mm',
            )
            regions.append(draw.textbbox(
                subsection['text_position'],
                label,
                font=font,
                anchor='mm',
            ))

        if self.subsections:
            footer_font = next(iter(self.subsections.values()))['font']
            if self.last_prediction_time is not None:
                updated_text = f"Last updated {self.last_prediction_time:%H:%M}"
                if not self.available:
                    updated_text += " (offline)"
            elif not self.available:
                updated_text = "Transport service unavailable"
            else:
                updated_text = None

            if updated_text is not None:
                footer_position = (framebuffer.width // 2, framebuffer.height - self.last_updated_margin)
                draw.text(
                    footer_position,
                    updated_text,
                    fill=0,
                    font=footer_font,
                    anchor='ms',
                )
                regions.append(draw.textbbox(footer_position, updated_text, font=footer_font, anchor='ms'))

        if regions:
            self.region = (
                min(box[0] for box in regions),
                min(box[1] for box in regions),
                max(box[2] for box in regions),
                max(box[3] for box in regions),
            )
