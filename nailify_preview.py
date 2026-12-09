"""Compatibility exporter for the original comparison CLI."""
from animations import flow, soft
from exporters.apng import write_animation
from exporters.gif import write_gif


def export(source, assignments, durations, output_dir, *, gif_motion="flow"):
    for name, algorithm in (("soft", soft), ("flow", flow)):
        clips = algorithm.render(source, assignments, durations)
        frames, delays = clips["laugh"]
        write_animation(frames, output_dir / f"laugh-{name}.png", delays, loop=0)
        if name == gif_motion:
            for clip in ("laugh", "roundtrip"):
                frames, delays = clips[clip]
                write_gif(frames, output_dir / f"{clip}.gif", delays)
            for clip, filename, loop in (("intro", "intro.png", 1), ("exact", "laugh.png", 0)):
                frames, delays = clips[clip]
                write_animation(frames, output_dir / filename, delays, loop=loop)
            intro_ms = sum(clips["intro"][1][:-1])
    write_demo(output_dir, source.shape[1], source.shape[0], intro_ms)


def write_demo(output_dir, width, height, intro_ms):
    output_dir.joinpath("demo.html").write_text(f"""<!doctype html>
<html lang="zh-CN">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Nailify 像素流动对照</title>
<style>
  body {{ margin: 0; min-height: 100vh; display: grid; place-items: center;
         background: #16191c; color: #f4f6f8; font: 1rem system-ui, sans-serif; }}
  main {{ width: min(92vw, 56rem); margin: 1.5rem auto; text-align: center; }}
  section {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 1.1rem; }}
  figure {{ margin: 0; }}
  figcaption {{ margin: .65rem 0; }}
  img {{ display: block; width: 100%; height: auto; image-rendering: pixelated;
         background: #262a2e; border-radius: .4rem; }}
  nav {{ display: flex; flex-wrap: wrap; gap: 1rem; justify-content: center;
        align-items: center; margin-top: 1rem; }}
  button {{ font: inherit; padding: .45rem .85rem; cursor: pointer; }}
  a {{ color: #bae6fd; }}
  @media (max-width: 480px) {{ section {{ gap: .5rem; }} figcaption {{ font-size: .86rem; }} }}
</style>
<main>
  <section aria-label="像素流动效果对照">
    <figure>
      <figcaption>开场像素汇聚，笑动作柔和衔接</figcaption>
      <img width="{width}" height="{height}" data-loop="laugh-soft.png" alt="像素滑入奶龙首帧后，笑动作逐帧柔和衔接">
    </figure>
    <figure>
      <figcaption>笑动作连续轨迹，减弱排斥</figcaption>
      <img width="{width}" height="{height}" data-loop="laugh-flow.png" alt="笑动作使用连续的像素轨迹和低强度排斥">
    </figure>
  </section>
  <nav>
    <button type="button" id="replay">同时从原图重播</button>
    <a href="roundtrip.gif">查看每轮回到原图的 GIF</a>
  </nav>
</main>
<script>
  const displays = [...document.querySelectorAll("img[data-loop]")]
  for (const display of displays) {{
    const image = new Image()
    image.src = display.dataset.loop
  }}
  let run = 0
  let timer
  function replay() {{
    clearTimeout(timer)
    const play = ++run
    let loaded = 0
    for (const display of displays) {{
      display.onload = () => {{
        if (play !== run || ++loaded !== displays.length) return
        timer = setTimeout(() => {{
          for (const screen of displays) {{
            screen.onload = null
            screen.src = screen.dataset.loop
          }}
        }}, {intro_ms})
      }}
      display.src = "intro.png?play=" + play
    }}
  }}
  document.getElementById("replay").onclick = replay
  replay()
</script>
</html>
""", encoding="utf-8")
