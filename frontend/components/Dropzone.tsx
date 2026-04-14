"use client";

import clsx from "clsx";
import { useCallback, useRef, useState } from "react";

interface DropzoneProps {
  onFile: (file: File) => void;
  disabled?: boolean;
}

export function Dropzone({ onFile, disabled }: DropzoneProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);

  const handle = useCallback(
    (file: File | null | undefined) => {
      if (!file) return;
      onFile(file);
    },
    [onFile],
  );

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        if (!disabled) setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        if (disabled) return;
        const file = e.dataTransfer.files?.[0];
        handle(file);
      }}
      className={clsx(
        "flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-10 text-center transition",
        drag
          ? "border-brand-500 bg-brand-50"
          : "border-slate-300 bg-white hover:border-brand-500",
        disabled && "cursor-not-allowed opacity-60",
      )}
    >
      <svg
        className="mb-3 h-10 w-10 text-brand-500"
        fill="none"
        stroke="currentColor"
        strokeWidth="1.5"
        viewBox="0 0 24 24"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d="M3 16.5v2.25A2.25 2.25 0 0 0 5.25 21h13.5A2.25 2.25 0 0 0 21 18.75V16.5M16.5 12 12 7.5m0 0L7.5 12M12 7.5V21"
        />
      </svg>
      <p className="text-base font-medium text-slate-900">
        Drop an EOB here, or click to upload
      </p>
      <p className="mt-1 text-sm text-slate-500">
        PDF, PNG, or JPG — up to 25 MB
      </p>
      <button
        type="button"
        disabled={disabled}
        onClick={() => inputRef.current?.click()}
        className="mt-5 rounded-full bg-brand-500 px-5 py-2 text-sm font-semibold text-white shadow hover:bg-brand-600 disabled:bg-slate-400"
      >
        Choose file
      </button>
      <input
        ref={inputRef}
        type="file"
        accept="application/pdf,image/png,image/jpeg"
        hidden
        onChange={(e) => handle(e.target.files?.[0])}
      />
    </div>
  );
}
