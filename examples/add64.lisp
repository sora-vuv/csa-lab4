(include "io.lisp")
; Input and output use pairs of signed words, high part first.
(let ((ah (read-int)) (al (read-int))
      (bh (read-int)) (bl (read-int)))
  (let ((lo (+ al bl)))
    (print-int (+ (+ ah bh) (u< lo al)))
    (write-byte 32)
    (print-int lo)
    (write-byte 10)))
