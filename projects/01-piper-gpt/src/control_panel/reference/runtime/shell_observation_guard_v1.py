"""Shell perception checks use observed bounds only; no simulator object lookup."""
import re,numpy as np
def install():
 from guava.tools import piper_tools as pt
 estimate=pt._estimate
 def checked(ctx,target):
  if ctx.env.cfg.task!='shell_game':return estimate(ctx,target)
  if re.fullmatch(r'cup[ _-]*[123abc]',target.lower().strip()):
   raise RuntimeError('Unbound cup identifier. Use a visually distinct description such as leftmost green cup, middle green cup, or rightmost green cup; these names refer to the current image, not persistent object IDs.')
  m=estimate(ctx,target);ext=m['high']-m['low']
  if 'cube' in target.lower() and max(ext)>.06:raise RuntimeError('Cube mask includes a larger object; do not align or grasp. Reveal the cube and observe again.')
  if 'cup' in target.lower() and max(ext[:2])>.12:raise RuntimeError('Cup mask merges objects; select one visible distinct cup.')
  return m
 pt._estimate=checked
