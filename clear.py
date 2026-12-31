import betterepd7in5


def main():
    print("Clearing the screen...")
    handler = betterepd7in5.EPD(betterepd7in5.RaspberryPi())
    handler.clear()
    handler.sleep()


if __name__ == "__main__":
    main()
