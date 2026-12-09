"""Object-dependent planning height; consumes the environment's existing floor."""
import math

def noncontact_grasp_height(*,surface_z_mm,table_z_mm,finger_floor_z_mm,
        opening_m,opening_axis_z,preferred_depth_mm=24.,height_fraction=.45,tracking_reserve_mm=2.):
    values=(surface_z_mm,table_z_mm,finger_floor_z_mm,opening_m,opening_axis_z,height_fraction,tracking_reserve_mm)
    if preferred_depth_mm is not None: values=(*values,preferred_depth_mm)
    if not all(math.isfinite(v) for v in values):raise ValueError('Nonfinite grasp height inputs')
    height=surface_z_mm-table_z_mm
    if height<=0 or not 0<opening_m<=.1 or abs(opening_axis_z)>1.00001 or (preferred_depth_mm is not None and preferred_depth_mm<=0) or not 0<height_fraction<1 or tracking_reserve_mm<0:
        raise ValueError('Invalid grasp height inputs')
    lower_tip_offset=opening_m*500*abs(opening_axis_z)
    desired_depth=height_fraction*height
    if preferred_depth_mm is not None: desired_depth=min(preferred_depth_mm,desired_depth)
    target=max(surface_z_mm-desired_depth,finger_floor_z_mm+lower_tip_offset+tracking_reserve_mm)
    if target>=surface_z_mm-2.:
        raise RuntimeError('当前桌面余量及夹指倾斜不足以形成非接触抓取；需要更准确标定或适配夹指姿态，不能自动启用触桌')
    return {'mode':'noncontact','surface_z_mm':surface_z_mm,'table_z_mm':table_z_mm,
        'object_height_mm':height,'preferred_depth_mm':preferred_depth_mm,
        'height_fraction':height_fraction,'desired_depth_mm':desired_depth,
        'depth_rule':'fraction_of_current_object_height' if preferred_depth_mm is None else 'capped_height_fraction',
        'effective_depth_mm':surface_z_mm-target,'target_midpoint_z_mm':target,
        'environment_finger_floor_z_mm':finger_floor_z_mm,
        'lower_finger_offset_mm':lower_tip_offset,'tracking_reserve_mm':tracking_reserve_mm,
        'predicted_lowest_finger_z_mm':target-lower_tip_offset,
        'contact_mode_enabled':False,'table_contact_detector_verified':False}
