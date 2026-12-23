import { useEffect, useState } from 'react'
import { Button, ButtonProps } from '@mui/material'
import CopyIcon from '@mui/icons-material/ContentCopy'
import CopiedIcon from '@mui/icons-material/Check'

const copy = async (text: string) => {
  // Browsers only offer the clipboard over HTTPS and on this computer itself.
  if (navigator.clipboard) return navigator.clipboard.writeText(text)
  const field = document.createElement('textarea')
  field.value = text
  field.style.position = 'fixed'
  document.body.append(field)
  field.select()
  const copied = document.execCommand('copy')
  field.remove()
  if (!copied) throw new Error('The browser refused')
}

interface Props extends Omit<ButtonProps, 'onClick' | 'children'> {
  text: string
  /** What the button says, for example "Copy better prompt". */
  label?: string
}

const CopyButton: React.FC<Props> = ({ text, label = 'Copy', ...button }) => {
  const [state, setState] = useState<'idle' | 'copied' | 'failed'>('idle')

  useEffect(() => {
    if (state === 'idle') return
    const timer = setTimeout(() => setState('idle'), 2500)
    return () => clearTimeout(timer)
  }, [state])

  return (
    <Button
      size="small"
      startIcon={state === 'copied' ? <CopiedIcon /> : <CopyIcon />}
      {...button}
      onClick={() =>
        copy(text).then(
          () => setState('copied'),
          () => setState('failed'),
        )
      }
    >
      <span aria-live="polite">
        {{ idle: label, copied: 'Copied', failed: 'Select and copy the text' }[state]}
      </span>
    </Button>
  )
}

export default CopyButton
