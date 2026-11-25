ΤΑΛΙΣ — Email επιδοτούμενων προγραμμάτων κατάρτισης

subject.txt: Θέμα email (UTF-8).
original.txt: Plain-text σώμα (UTF-8), χωρίς τις εσωτερικές κεφαλίδες προώθησης.
original.html: HTML σώμα με CID εικόνα, προτεινόμενο για MIME αποστολή.
invitation.html: HTML με ενσωματωμένη Base64 εικόνα, όπως στο προηγούμενο παράδειγμα. Κατάλληλο για προεπισκόπηση σε browser. Ορισμένοι email clients δεν εμφανίζουν Base64 data URI.
image001.png: Αυθεντικό λογότυπο από το MSG.

Για MIME email: multipart/alternative (text/plain, multipart/related με text/html και image/png).
Content-ID εικόνας: <image001.png@01DD7C38.A9160BB0>
Content-Disposition: inline

Δεν περιλαμβάνονται τα εσωτερικά From/Sent/To/Subject του προωθημένου μηνύματος. Το ερωτηματολόγιο, η υπογραφή και οι αποποιήσεις διατηρήθηκαν.
