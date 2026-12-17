"""Optional local OCR probe, isolated from model predictions and participant logs."""
from importlib.metadata import version
from statistics import mean
from time import perf_counter


def probe(cases, predictions, font_path):
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from app.ocr import _engine

    engine = _engine()
    font = ImageFont.truetype(str(font_path), 26)
    timings = []
    for case, row in zip(cases, predictions):
        text = case['dialogue']
        lines = [text[i:i+22] for i in range(0, len(text), 22)]
        image = Image.new('RGB', (620, 44*len(lines)+24), 'white')
        draw = ImageDraw.Draw(image)
        for i, line in enumerate(lines):
            draw.text((14, 12+i*44), line, font=font, fill='#191919')
        pixels = np.asarray(image)
        start = perf_counter()
        boxes, _ = engine(pixels, use_cls=False)
        timings.append((perf_counter()-start)*1000)
        def order(box):
            x, y = box[0][0]
            return round((y-12)/44), x
        row['ocr'] = ''.join(box[1] for box in sorted(boxes or [], key=order))
    return dict(engine='RapidOCR ' + version('rapidocr-onnxruntime'), font=font_path.name,
                n=len(timings), mean_ms=mean(timings),
                p95_ms=sorted(timings)[(95*len(timings)-1)//100])
