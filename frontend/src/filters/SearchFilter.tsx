import SearchIcon from "@mui/icons-material/Search"
import { InputAdornment } from "@mui/material"
import clsx from "clsx"
import debounce from "lodash/debounce"
import { useTranslate } from "ra-core"
import { useEffect, useState } from "react"
import {
  ResettableTextField,
  type SearchInputProps,
  useInput,
  useResourceContext,
} from "react-admin"

export function SearchFilter({ source, className, ...props }: SearchInputProps) {
  const translate = useTranslate()
  const { field } = useInput({ source, ...props })
  const [searchValue, setSearchValue] = useState(field.value || "")
  const resource = useResourceContext()

  // The filter form has no default values, so filters applied from the URL or the store
  // arrive after mount and have to be reflected in the local input state
  useEffect(() => {
    setSearchValue(field.value || "")
  }, [field.value])

  const onBlur = () => field.onChange(searchValue)
  const label = translate(`resources.${resource}.fields.${source}`)

  return (
    <ResettableTextField
      resettable
      ref={field.ref}
      label={label}
      value={searchValue}
      onBlur={debounce(onBlur, 500)}
      placeholder={translate("muffin.action.search")}
      onChange={(e) => setSearchValue(e.target?.value ?? e)}
      onKeyUp={(e) => {
        if (e.key === "Enter") field.onChange(searchValue)
      }}
      {...props}
      className={clsx("ra-input", `ra-input-${source}`, className)}
      slotProps={{
        input: {
          endAdornment: (
            <InputAdornment position="end">
              <SearchIcon color="disabled" />
            </InputAdornment>
          ),
        },
      }}
    />
  )
}
