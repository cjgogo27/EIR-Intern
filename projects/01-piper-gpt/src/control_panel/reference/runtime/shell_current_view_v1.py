"""Spatial cup names bind to the current image; do not merge different ranked instances."""
def install():
 from guava.tools import piper_tools as pt
 previous=pt._estimate
 def estimate(ctx,target):
  if ctx.env.cfg.task!='shell_game':return previous(ctx,target)
  views=getattr(ctx,'_piper_scan_views',None)
  if views:ctx._piper_scan_views=views[-1:]
  try:return previous(ctx,target)
  finally:
   if views:ctx._piper_scan_views=views
 pt._estimate=estimate
