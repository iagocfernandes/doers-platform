import { Color, MathUtils } from './vendor/three.js';
import { normalizeOfficeHour, officeTimePeriod, officeLightingDelta } from './office-time-controller.js';
// Compatibility exports; UI imports the pure controller, keeping Three lazy.
export {
  OFFICE_TIME_KEY, OFFICE_TIME_ZONE, officeHourAt, normalizeOfficeHour, officeLocalHour, officeLightingDelta,
  officeTimePeriod, readOfficeTimePreference, createOfficeTimeController,
} from './office-time-controller.js';

// Art-directed office clock, not astronomy. Endpoints match across midnight.
// Colors are interpolated in Three's linear working space, never CSS-filtered UI.
const KEYS = [
  [0,  '#182334','#99b0d8','#353951', .85,'#9ab8ed', .08,'#a9c3e4', .30, 34],
  [5,  '#222e42','#a9bbdb','#3c4056', .90,'#b5c5ef', .08,'#b8cbe3', .30, 32],
  [7,  '#e9daca','#ffdfb5','#8c8984', 1.65,'#ffcb92',1.65,'#dce9f6', .48, 14],
  [10, '#e5ebec','#fff3dc','#a0a79b',2.15,'#fff1d4',2.25,'#e4edf5', .62,  2],
  [14, '#e8eff2','#fff9ea','#a7aaa2',2.30,'#fff7e9',2.30,'#f0f4f4', .65,  0],
  [17, '#ebdacd','#ffdfb9','#9b8e8a',1.75,'#ffbe88',1.75,'#d4dff2', .46, 14],
  [18.5,'#ab8390','#ebbdc3','#65566d',1.10,'#ff9f70', .65,'#b9cbea', .35, 27],
  [20, '#26334a','#a8b9db','#3c4059', .85,'#a8c0ef', .08,'#a9c3e4', .30, 34],
  [24, '#182334','#99b0d8','#353951', .85,'#9ab8ed', .08,'#a9c3e4', .30, 34],
].map(([hour,background,sky,ground,ambient,sun,sunIntensity,fill,fillIntensity,interior]) => ({
  hour, background:new Color(background), sky:new Color(sky), ground:new Color(ground),
  ambient, sun:new Color(sun), sunIntensity, fill:new Color(fill), fillIntensity, interior,
}));
const COLORS = ['background','sky','ground','sun','fill'];
const NUMBERS = ['ambient','sunIntensity','fillIntensity','interior'];

export function sampleOfficeLighting(hour) {
  hour = normalizeOfficeHour(hour);
  const index = KEYS.findIndex(key => key.hour > hour);
  const a = KEYS[index-1], b = KEYS[index];
  const t = MathUtils.smoothstep(hour, a.hour, b.hour);
  const result = { hour, period:officeTimePeriod(hour) };
  for (const key of COLORS) result[key] = a[key].clone().lerp(b[key], t);
  for (const key of NUMBERS) result[key] = MathUtils.lerp(a[key], b[key], t);
  // Continuous east→west arc. Soft fill at night; no real ephemeris.
  const angle = (hour-6)/24 * Math.PI*2;
  result.sunX = -Math.cos(angle)*17;
  result.sunY = 3 + Math.max(0, Math.sin(angle))*19;
  result.sunZ = 6 + Math.sin(angle)*4;
  return result;
}

export function blendOfficeLighting(current, target, seconds, reducedMotion = false) {
  if (!current || reducedMotion) return sampleOfficeLighting(target.hour);
  const t = 1-Math.exp(-officeLightingDelta(seconds)*4);
  const result = {hour:target.hour, period:target.period};
  for (const key of COLORS) result[key] = current[key].clone().lerp(target[key], t);
  for (const key of [...NUMBERS, 'sunX','sunY','sunZ']) result[key] = MathUtils.lerp(current[key],target[key],t);
  return result;
}
