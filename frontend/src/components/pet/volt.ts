import { compileCached, type CharacterSpec } from 'wobnimo'
import { volt as original } from 'wobnimo/characters/volt'
import { metekLogoShader } from './metekLogo'

export const volt: CharacterSpec = {
  ...original,
  // Remove the lamp and its housing; the logo is ink on the existing curved shell.
  parts: original.parts.filter(
    (part) => !(part.bone === 'body' && ['rubber', 'lamp'].includes(part.material)),
  ),
}

// Wobnimo 0.2 exposes its compiled shader but has no image texture option.
// Customize this spec's cached material code; the engine still owns all animation,
// lighting, occlusion and context restoration. The upstream spec is never modified.
const compiled = compileCached(volt)
const body = compiled.bones.find((bone) => bone.name === 'body')!.index
const shell = compiled.materials.indexOf('shell') + 1
const materialEnd = '  return m;\n}'
if (!compiled.fragment.includes(materialEnd)) throw new Error('Wobnimo material shader changed')
compiled.fragment = compiled.fragment
  .replace('Material getMaterial(', `${metekLogoShader}\nMaterial getMaterial(`)
  .replace(
    materialEnd,
    `
  if (k == ${shell}) {
    vec3 local = (uBones[${body}] * vec4(p, 1.0)).xyz;
    vec2 uv = (local.xy - vec2(-0.225, 0.451)) / vec2(0.45, -0.142);
    if (local.z > 0.15 && all(greaterThanEqual(uv, vec2(0.0))) && all(lessThanEqual(uv, vec2(1.0)))) {
      vec4 logo = sampleMetekLogo(uv);
      m.albedo = mix(m.albedo, logo.rgb, logo.a);
    }
  }
${materialEnd}`,
  )

// Keep Volt's white shell and cyan accents.
export const voltPalette = {
  shell: '#f6fbff',
  trim: '#52ccdf',
  lamp: '#8df6ff',
  bulb: '#8df6ff',
  ring: '#8df6ff',
}
