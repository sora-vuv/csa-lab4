(include "io.lisp")
(let ((name (buffer 64)))
  (puts "What is your name?\n")
  (if (< (read-line name 64) 0)
      (puts "Name too long\n")
      (progn
        (puts "Hello, ")
        (puts name)
        (puts "!\n"))))
