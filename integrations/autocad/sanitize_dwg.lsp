;; Cad-Lab Safe DWG Sanitization Routine (AutoLISP)
;; Never overwrites the original authoritative DWG — runs against a working copy opened by accoreconsole.exe.

(defun c:CADLAB_SANITIZE ( / )
  (princ "\n[Cad-Lab] Starting safe DWG sanitization...\n")
  (command "_.AUDIT" "_Y")
  (command "_.-PURGE" "_R" "*" "_N")
  (command "_.-PURGE" "_A" "*" "_N")
  (command "_.-SCALELISTEDIT" "_R" "_Y" "_E")
  (command "_.QSAVE")
  (princ "\n[Cad-Lab] Sanitization complete.\n")
  (princ)
)

(c:CADLAB_SANITIZE)
