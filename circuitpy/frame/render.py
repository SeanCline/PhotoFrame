"""Decode a photo into a screen-sized bitmap: jpegio, then bitmaptools.rotozoom.

Takes the displayio, bitmaptools and jpegio modules as arguments so the
desktop simulator can pass faithful stand-ins (tools/sim). All buffers are
allocated once here and reused, since repeated multi-megabyte allocations
fragment the heap.
"""

from frame import geometry, jpeginfo


class RenderError(Exception):
    pass


class Renderer:
    def __init__(self, displayio, bitmaptools, jpegio, screen_w, screen_h,
                 scratch_w=geometry.SCRATCH_W, scratch_h=geometry.SCRATCH_H):
        self.bitmaptools = bitmaptools
        self.screen_w = screen_w
        self.screen_h = screen_h
        self.scratch_w = scratch_w
        self.scratch_h = scratch_h
        # 2048 x 2048 x 2 bytes: about 8 MB of PSRAM, once.
        self.scratch = displayio.Bitmap(scratch_w, scratch_h, 65536)
        self.decoder = jpegio.JpegDecoder()

    def render(self, path, dest, mismatch_mode):
        """Draw the photo at path into dest (a screen-sized RGB565_SWAPPED
        Bitmap). Raises RenderError with a reason if the photo is skipped."""
        try:
            info = jpeginfo.inspect(path)
        except jpeginfo.JpegError as e:
            raise RenderError(str(e))
        except OSError as e:
            raise RenderError("cannot read (%s)" % e)
        p = geometry.plan(info.width, info.height, info.orientation,
                          self.screen_w, self.screen_h, mismatch_mode,
                          self.scratch_w, self.scratch_h)
        if p is None:
            raise RenderError("too large (%dx%d)" % (info.width, info.height))
        try:
            w, h = self.decoder.open(path)
            if (w, h) != (info.width, info.height):
                raise RenderError("decoder sees %dx%d" % (w, h))
            x1, y1, x2, y2 = p.crop
            self.decoder.decode(self.scratch, scale=p.shift, x1=x1, y1=y1, x2=x2, y2=y2)
        except RenderError:
            raise
        except Exception as e:  # jpegio raises RuntimeError/ValueError/OSError
            raise RenderError("decode failed (%s: %s)" % (type(e).__name__, e))

        bt = self.bitmaptools
        # Always clear: rotozoom only writes pixels that map into the source,
        # so rounding at the edges would otherwise leave the previous photo.
        bt.fill_region(dest, 0, 0, self.screen_w, self.screen_h, 0)
        bt.rotozoom(dest, self.scratch,
                    ox=self.screen_w // 2, oy=self.screen_h // 2,
                    dest_clip0=(0, 0), dest_clip1=(self.screen_w, self.screen_h),
                    px=p.decoded_w // 2, py=p.decoded_h // 2,
                    # The scratch bitmap is larger than this photo; never
                    # sample outside the freshly decoded region.
                    source_clip0=(0, 0), source_clip1=(p.decoded_w, p.decoded_h),
                    angle=p.angle, scale=p.scale)
        return info, p
