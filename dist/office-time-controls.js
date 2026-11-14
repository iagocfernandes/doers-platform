import { createOfficeTimeController } from './office-time-controller.js';

/** Automatic scene lighting only. The legacy mount name preserves the Office API. */
export function mountOfficeTimeControls(_surface, {onChange = () => {}} = {}) {
  // No DOM and no localStorage: previous day/night/preview choices cannot pin the scene.
  const clock = createOfficeTimeController({onChange});
  return {
    snapshot: clock.snapshot,
    setAvailable() {},
    destroy: clock.destroy,
  };
}
