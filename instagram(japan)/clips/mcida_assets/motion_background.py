from pathlib import Path
import math, random, subprocess
from PIL import Image, ImageDraw, ImageFilter
import imageio_ffmpeg

p = Path(__file__).resolve().parent
width, height = 540, 960
base = Image.new('RGB', (width, height))
pixels = base.load()
for y in range(height):
    ratio = y / height
    color = tuple(int(a * (1-ratio) + b * ratio) for a,b in zip((37,43,83),(211,134,142)))
    for x in range(width):
        pixels[x,y] = color
random.seed(42)
lights = [(random.randrange(width),random.randrange(height),random.randrange(3,13),random.random()*6.28) for _ in range(36)]
ff = imageio_ffmpeg.get_ffmpeg_exe()
out = p.parent / 'MeloMance_Love_Maybe_original_motion_KO_JA.mp4'
command = [ff,'-y','-v','error','-f','rawvideo','-pix_fmt','rgb24','-s','540x960','-r','30','-i','-','-i',str(p/'audio.m4a'),'-vf',f"scale=1080:1920,ass={p/'sub.ass'}:fontsdir=/System/Library/Fonts,format=yuv420p",'-t','40','-c:v','libx264','-preset','veryfast','-crf','18','-threads','4','-c:a','copy','-movflags','+faststart',str(out)]
process = subprocess.Popen(command,stdin=subprocess.PIPE)
for frame in range(1200):
    t=frame/30
    image=base.copy()
    glow=Image.new('RGBA',(width,height))
    d=ImageDraw.Draw(glow)
    for x,y,r,phase in lights:
        xx=(x+14*math.sin(t*.3+phase))%width
        yy=(y-t*9)%height
        alpha=int(35+30*(1+math.sin(t*.7+phase))/2)
        d.ellipse((xx-r,yy-r,xx+r,yy+r),fill=(255,224,179,alpha))
    glow=glow.filter(ImageFilter.GaussianBlur(4))
    image=Image.alpha_composite(image.convert('RGBA'),glow)
    d=ImageDraw.Draw(image)
    # A quiet riverside promenade with two people turning towards each other.
    d.ellipse((-180,500,720,1000),fill=(49,50,75))
    d.line((0,610,540,610),fill=(225,179,156),width=2)
    for x in (65,475):
        d.line((x,610,x,350),fill=(34,36,57),width=5)
        d.ellipse((x-13,339,x+13,365),fill=(255,226,161))
    sway=math.sin(t*.7)*2
    for x,lean in [(238,1),(294,-1)]:
        cx=x+sway*lean
        d.ellipse((cx-10,474,cx+10,496),fill=(31,32,53))
        d.rounded_rectangle((cx-13,495,cx+13,552),radius=10,fill=(31,32,53))
        d.line((cx-7,548,cx-10,602),fill=(31,32,53),width=8)
        d.line((cx+7,548,cx+10,602),fill=(31,32,53),width=8)
        d.line((cx+lean*8,507,266,535+sway),fill=(31,32,53),width=6)
    process.stdin.write(image.convert('RGB').tobytes())
process.stdin.close()
if process.wait(): raise RuntimeError('Video render failed')
