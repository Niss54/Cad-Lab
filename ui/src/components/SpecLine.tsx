import { NO_DEVICE, type ConstraintSheet, type DeviceTwin } from '../types'

const mm = (v: number) => v.toLocaleString('en-US', { maximumFractionDigits: 1 })

// a twin's name without its notes ("ASUS ZenScreen MB169CK (spec size; ...)" -> "ASUS ZenScreen MB169CK")
const shortName = (name: string) => name.replace(/\s*\(.*\)\s*$/, '')

interface Props {
  sheet: ConstraintSheet | null
  // the run's device twin when the page has it (a library twin, or one built from the person's numbers)
  twin: DeviceTwin | null
}

// what the request was read as, once the run's spec is known: the part, its device and every size it gives
export default function SpecLine({ sheet, twin }: Props) {
  if (!sheet) return null
  const device =
    sheet.device_id === NO_DEVICE
      ? 'none'
      : twin
        ? shortName(twin.name)
        : sheet.device_id.startsWith('tmp_')
          ? 'a device from your numbers'
          : sheet.device_id
  const sizes = sheet.sizes ?? []
  return (
    <section aria-label="What Caliper understood" className="flex flex-col gap-0.5 rounded-[4px] border border-divider px-3 py-2 text-[0.8125rem] leading-5">
      <p className="[overflow-wrap:anywhere]">
        <span className="text-secondary">Designing: </span>
        <span className="font-medium">{sheet.part ?? sheet.notes}</span>
      </p>
      <p className="[overflow-wrap:anywhere]">
        <span className="text-secondary">Device: </span>
        {device}
      </p>
      <p className="[overflow-wrap:anywhere]">
        <span className="text-secondary">Sizes: </span>
        {sizes.length ? (
          sizes.map((s, i) => (
            <span key={i}>
              {i > 0 && ', '}
              {s.what} <span className="num">{mm(s.mm)} mm</span>
            </span>
          ))
        ) : (
          <span className="text-muted">none given</span>
        )}
      </p>
    </section>
  )
}
