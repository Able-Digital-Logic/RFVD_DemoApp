Firmware files this kit allows. manifest.json holds their SHA-256 checksums and the
memory addresses the program reads; the addresses are valid for these files only.

  bringup_bench.hex        bench firmware: screen, buttons, sensors, charger readings.
                           Loaded in E4 with STM32CubeProgrammer. The same file as in
                           the kit of 2026-11-18.
  bringup_3c.hex           storage test firmware: memory chip and microSD card. NO
                           SCREEN. Loaded by the program in E7, which puts
                           bringup_bench.hex back at the end. Do not load it by hand.
  bench_measure.hex        measurement firmware: ADC, recording, screen. Loaded by the
                           program in E10.
  bench_measure_spe.hex    the same with the other start method of the ADC stream.
  bench_measure_nocrc.hex  the same without the hardware checksum on the ADC stream.
                           The program loads one of these two by itself when the ADC
                           self-test row of E10 asks for it, and records which.

bringup_bench.hex and the three bench_measure files cannot start the switching regulator
and never enable charging: those paths are closed in the files (reviewed in the source
and in the built files, not on a board). bringup_3c.hex does not start the switching
regulator or the charger by itself, and the program never asks it to.
What no firmware can do: with a USB cable in the board while the firmware is not running
(during programming, in the bootloader, with a dark screen), the charger chip acts on
its own defaults and charges into the bench supply. Keep USB unplugged.

None of these files has been run on a board. Check the files:  py rfvd_lab.py check
